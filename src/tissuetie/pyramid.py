import gzip
import json
import collections
import math
import shutil
import threading
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path

import imagecodecs
import numpy as np
import tifffile
import zarr
from PIL import Image

from . import threads

TILE = 512
TILE_CACHE_MB = 96
OVERVIEW_CACHE_MB = 64
SERVE_TILE = 256
JPEG_LEVEL = 90
SERVE_JPEG_LEVEL = 85
BAND = 2 * TILE
STANDARD = "OME-TIFF 6"
BIG_LEVEL_PIXELS = 40_000_000
MICRON_UNITS = {"micron", "microns", "µm", "um", "\\u00B5m", "μm"}
UNIT_TO_UM = {"µm": 1.0, "um": 1.0, "nm": 1e-3, "mm": 1e3, "cm": 1e4, "m": 1e6}


def _whole_reduction(base: tuple[int, int], level: tuple[int, int]) -> int | None:
    ratio = base[1] / level[1]
    top = int(base[1] / (level[1] - 1)) + 2 if level[1] > 1 else int(ratio) + 3
    fits = [r for r in range(max(1, int(ratio) - 1), top)
            if all(k in (-(-n // r), n // r) for n, k in zip(base, level))]
    powers = [r for r in fits if r & (r - 1) == 0]
    return min(powers or fits, key=lambda r: abs(r - ratio)) if fits else None


@dataclass
class PyramidInfo:
    path: str
    width: int
    height: int
    levels: int
    level_shapes: list[list[int]]
    um_per_px: float
    um_per_px_declared: float | None
    um_per_px_measured: float | None
    um_per_px_source: str
    tile_size: int = TILE
    compression: str = "jpeg"
    jpeg_level: int = JPEG_LEVEL
    standard: str = STANDARD
    source: str = ""
    source_bytes: int = 0
    warnings: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        return asdict(self)


class PixelSizeError(ValueError):
    pass


PLACEHOLDER_DPI = (72.0, 96.0)
SQUARE_TOLERANCE = 0.01


def _ratio(tag) -> float:
    if tag is None:
        return 0.0
    num, den = tag.value if isinstance(tag.value, tuple) else (tag.value, 1)
    return num / den if den else 0.0


def pixel_sizes(tif: tifffile.TiffFile) -> dict[str, float]:
    """Every pixel size in micrometres the file declares, by source: ome, imagej_resolution, tiff_resolution,
    aperio_mpp. A TIFF resolution of exactly 72 or 96 dpi is a writer's default and is left out. Raises PixelSizeError
    when a source gives different sizes in x and y."""
    name = Path(tif.filehandle.name).name
    out = {}
    if tif.is_ome and tif.ome_metadata:
        try:
            for el in ET.fromstring(tif.ome_metadata).iter():
                if el.tag.endswith("Pixels") and el.get("PhysicalSizeX"):
                    sx = UNIT_TO_UM.get(el.get("PhysicalSizeXUnit", "µm"))
                    sy = UNIT_TO_UM.get(el.get("PhysicalSizeYUnit", el.get("PhysicalSizeXUnit", "µm")))
                    if sx and sy:
                        x, y = float(el.get("PhysicalSizeX")) * sx, float(el.get("PhysicalSizeY", el.get("PhysicalSizeX"))) * sy
                        _square(name, "the OME metadata", x, y)
                        out["ome"] = x
                    break
        except ET.ParseError:
            pass
    page = tif.pages.first
    xres, yres, unit = page.tags.get("XResolution"), page.tags.get("YResolution"), page.tags.get("ResolutionUnit")
    rx, ry = _ratio(xres), _ratio(yres)
    if rx > 0:
        if tif.is_imagej and str((tif.imagej_metadata or {}).get("unit", "")).lower() in MICRON_UNITS:
            _square(name, "the ImageJ resolution", 1 / rx, 1 / ry if ry > 0 else 1 / rx)
            out["imagej_resolution"] = 1 / rx
        elif unit is not None and unit.value in (2, 3):
            per = 25_400.0 if unit.value == 2 else 10_000.0
            dpi = rx * (1.0 if unit.value == 2 else 2.54)
            mpp = per / rx
            if 0.01 <= mpp <= 50 and not any(abs(dpi - p) < 1e-6 for p in PLACEHOLDER_DPI):
                _square(name, "the TIFF resolution tags", mpp, per / ry if ry > 0 else mpp)
                out["tiff_resolution"] = mpp
    for token in (page.description or "").split("|"):
        key, _, value = token.partition("=")
        if key.strip().lower() == "mpp":
            try:
                out["aperio_mpp"] = float(value)
            except ValueError:
                pass
    return out


def _square(name: str, source: str, x: float, y: float) -> None:
    if abs(x - y) > SQUARE_TOLERANCE * min(x, y):
        raise PixelSizeError(f"{name}: {source} give {x:.4g} um per pixel in x and {y:.4g} um per pixel in y; "
                             "TissueTie needs square pixels. Resample the image to square pixels and run again.")


def measured_um_per_px(tif: tifffile.TiffFile) -> tuple[float | None, str]:
    """µm/px from the file, in the order OME, ImageJ resolution, TIFF resolution, Aperio MPP."""
    found = pixel_sizes(tif)
    for source in ("ome", "imagej_resolution", "tiff_resolution", "aperio_mpp"):
        if source in found:
            return found[source], source
    return None, "none"


def pixel_size_disagreements(found: dict[str, float], tolerance: float = 0.01) -> list[str]:
    names = list(found)
    out = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if abs(found[a] - found[b]) > tolerance * min(found[a], found[b]):
                out.append(f"{a} gives {found[a]:.4g} um per pixel but {b} gives {found[b]:.4g} um per pixel")
    return out


def unpack(src: Path, work_dir: Path) -> Path:
    """gunzip SRC into WORK_DIR (streamed, via a .part file); a plain file is returned as it is."""
    src = Path(src)
    if src.suffix != ".gz":
        return src
    work_dir.mkdir(parents=True, exist_ok=True)
    dest = work_dir / src.name[:-3]
    if dest.exists():
        return dest
    part = dest.with_name(dest.name + ".part")
    with gzip.open(src, "rb") as fin, open(part, "wb") as fout:
        shutil.copyfileobj(fin, fout, length=16 << 20)
    part.rename(dest)
    return dest


def missing_pixel_size(name: str) -> str:
    return (f"{name}: the file carries no pixel size and none was given. Give the tissue image's size in micrometres "
            "per pixel with --um-per-px; TissueTie does not guess it.")


def level_shapes(height: int, width: int, tile: int = TILE) -> list[tuple[int, int]]:
    shapes = [(height, width)]
    while max(shapes[-1]) >= tile:
        h, w = shapes[-1]
        shapes.append((math.ceil(h / 2), math.ceil(w / 2)))
    return shapes


def full_scale(a) -> float:
    """The value that maps to 255 for an array of this type: 255 for 8 bit, 65535 for 16 bit, and for other types
    1 when the values are within 0..1, 255 when within 0..255, else their maximum."""
    a = np.asarray(a)
    if a.dtype == np.uint8:
        return 255.0
    if a.dtype == np.uint16:
        return 65535.0
    top = float(np.nanmax(a)) if a.size else 1.0
    return 1.0 if top <= 1.0 else 255.0 if top <= 255.0 else top


def _rgb(a, full: float | None = None) -> np.ndarray:
    a = np.asarray(a)
    if a.ndim == 3 and a.shape[2] == 2:
        a = a[..., 0]
    elif a.ndim == 3 and a.shape[2] == 1:
        a = a[..., 0]
    if a.ndim == 2:
        a = np.repeat(a[..., None], 3, axis=2)
    if a.dtype == np.uint8 and a.shape[2] == 3:
        return a
    full = full or full_scale(a)
    f = a.astype(np.float32) * (255.0 / full)
    if a.shape[2] >= 4:
        alpha = np.clip(f[..., 3:4], 0, 255) / 255.0
        f = f[..., :3] * alpha + 255.0 * (1.0 - alpha)
    return np.clip(np.rint(f[..., :3]), 0, 255).astype(np.uint8)


def _open_source_level0(path: Path, tif: tifffile.TiffFile):
    series = tif.series[0]
    if series.axes not in ("YX", "YXS"):
        raise ValueError(f"{path.name}: unsupported axes {series.axes}")
    try:
        return tifffile.memmap(path, series=0, level=0, mode="r")
    except ValueError:
        return zarr.open_array(series.aszarr(level=0), mode="r")


def _half(band: np.ndarray) -> np.ndarray:
    h, w = band.shape[:2]
    if h % 2 or w % 2:
        band = np.pad(band, ((0, h % 2), (0, w % 2), (0, 0)), mode="edge")
    b = band.astype(np.uint16)
    return ((b[0::2, 0::2] + b[1::2, 0::2] + b[0::2, 1::2] + b[1::2, 1::2] + 2) // 4).astype(np.uint8)


def _tiles(src, nxt: np.ndarray | None, tile: int, full: float | None = None):
    """Yield SRC's tiles in row-major order, reading BAND rows at a time; fill NXT with the half-size level."""
    height = src.shape[0]
    for y0 in range(0, height, BAND):
        band = _rgb(src[y0:min(y0 + BAND, height)], full)
        if nxt is not None:
            half = _half(band)
            nxt[y0 // 2:y0 // 2 + half.shape[0]] = half
        for ty in range(0, band.shape[0], tile):
            for tx in range(0, band.shape[1], tile):
                yield band[ty:ty + tile, tx:tx + tile]


def build_pyramid(source: Path, dest: Path, *, um_per_px_declared: float | None = None, work_dir: Path | None = None,
                  name: str = "image", tile: int = TILE, jpeg_level: int = JPEG_LEVEL,
                  mismatch_tolerance: float = 0.02) -> PyramidInfo:
    """Tiled pyramidal OME-TIFF from a (possibly gzipped, single-strip) TIFF, in bounded memory.

    Level 0 is read in bands of BAND rows; each lower level is staged in a memory-mapped .npy under WORK_DIR.
    An unpacked copy of a .gz source is deleted afterwards; the .gz is kept.
    """
    source, dest = Path(source), Path(dest)
    work_dir = Path(work_dir or dest.parent / "_work")
    work_dir.mkdir(parents=True, exist_ok=True)
    raw = unpack(source, work_dir)
    staged: list[Path] = []
    try:
        with tifffile.TiffFile(raw) as tif:
            measured, how = measured_um_per_px(tif)
            level0 = _open_source_level0(raw, tif)
            height, width = level0.shape[:2]
            warnings = []
            if measured is None and um_per_px_declared is None:
                raise PixelSizeError(missing_pixel_size(source.name))
            if measured is not None and um_per_px_declared is not None \
                    and abs(measured - um_per_px_declared) > mismatch_tolerance * um_per_px_declared:
                warnings.append(f"the file's {how} gives {measured:.4f} µm/px and the declared {um_per_px_declared:.4f} µm/px "
                                "was used")
            mpp = float(um_per_px_declared) if um_per_px_declared is not None else measured
            if um_per_px_declared is not None:
                how = "declared"
            shapes = level_shapes(height, width, tile)
            levels = []
            for i, (h, w) in enumerate(shapes[1:], start=1):
                p = work_dir / f"{dest.stem}.level{i}.npy"
                staged.append(p)
                levels.append(np.lib.format.open_memmap(p, mode="w+", dtype=np.uint8, shape=(h, w, 3)))
            part = dest.with_name(dest.name + ".part")
            dest.parent.mkdir(parents=True, exist_ok=True)
            step = max(1, height // 512)
            full = full_scale(level0[::step, ::max(1, width // 512)])
            common = dict(dtype=np.uint8, tile=(tile, tile), compression="jpeg", compressionargs={"level": jpeg_level},
                          photometric="rgb", resolutionunit="CENTIMETER")
            with tifffile.TiffWriter(part, bigtiff=True, ome=True) as tw:
                tw.write(_tiles(level0, levels[0] if levels else None, tile, full), shape=(height, width, 3),
                         subifds=len(levels), resolution=(1e4 / mpp, 1e4 / mpp),
                         metadata={"axes": "YXS", "Name": name, "PhysicalSizeX": mpp, "PhysicalSizeXUnit": "µm",
                                   "PhysicalSizeY": mpp, "PhysicalSizeYUnit": "µm"}, **common)
                for i, arr in enumerate(levels):
                    nxt = levels[i + 1] if i + 1 < len(levels) else None
                    lm = mpp * 2 ** (i + 1)
                    tw.write(_tiles(arr, nxt, tile), shape=arr.shape, subfiletype=1,
                             resolution=(1e4 / lm, 1e4 / lm), **common)
                    arr.flush()
            del levels, level0
            arr = nxt = None
            part.replace(dest)
        info = PyramidInfo(path=str(dest), width=width, height=height, levels=len(shapes),
                           level_shapes=[list(s) for s in shapes], um_per_px=mpp,
                           um_per_px_declared=um_per_px_declared, um_per_px_measured=measured, um_per_px_source=how,
                           tile_size=tile, jpeg_level=jpeg_level, source=source.name,
                           source_bytes=raw.stat().st_size, warnings=warnings)
        check_pyramid(dest, info)
        return info
    finally:
        for p in staged:
            p.unlink(missing_ok=True)
        if raw != source:
            raw.unlink(missing_ok=True)


def check_pyramid(path: Path, info: PyramidInfo | dict) -> None:
    """Raise unless PATH opens with INFO's level shapes and its smallest level decodes."""
    expected = [tuple(s) for s in (info.level_shapes if isinstance(info, PyramidInfo) else info["level_shapes"])]
    with open_pyramid(path) as pyr:
        if [tuple(s) for s in pyr.level_shapes] != expected:
            raise ValueError(f"{Path(path).name}: levels {pyr.level_shapes} != {expected}")
        pyr.level(pyr.n_levels - 1)[:]


def write_info(info: PyramidInfo, path: Path) -> None:
    path.write_text(json.dumps(info.to_json(), indent=1))


def read_info(path: Path) -> PyramidInfo:
    return PyramidInfo(**json.loads(Path(path).read_text()))


def _read_reduced(level, um_per_px: float, target_um_per_px: float, limit: int = BIG_LEVEL_PIXELS) -> tuple[np.ndarray, float]:
    """LEVEL as uint8 RGB. A level of more than LIMIT pixels is read in bands and averaged down by the whole factor that
    keeps it at least as fine as the target, so a single-level slide is never held whole; returns the array and its
    micrometres per pixel."""
    height, width = level.shape[:2]
    factor = int(max(1.0, math.floor(target_um_per_px / um_per_px + 1e-9)))
    if height * width <= limit or factor == 1:
        return _rgb(level[:]), um_per_px
    full = full_scale(level[::max(1, height // 256), ::max(1, width // 256)])
    out = np.empty((math.ceil(height / factor), math.ceil(width / factor), 3), np.uint8)
    rows = factor * max(1, 128 // factor)

    def reduce(y0: int):
        band = _rgb(level[y0:min(y0 + rows, height)], full)
        pad_y, pad_x = -band.shape[0] % factor, -band.shape[1] % factor
        if pad_y or pad_x:
            band = np.pad(band, ((0, pad_y), (0, pad_x), (0, 0)), mode="edge")
        small = band.reshape(band.shape[0] // factor, factor, band.shape[1] // factor, factor, 3).mean(axis=(1, 3), dtype=np.float32)
        return y0, np.rint(small).astype(np.uint8)

    for y0, small in threads.pmap(reduce, range(0, height, rows)):
        out[y0 // factor:y0 // factor + small.shape[0]] = small
    return out, um_per_px * factor


class _CachedLevel:
    def __init__(self, pyr, level: int):
        self._pyr, self._level = pyr, level
        self.shape = pyr._levels[level].shape
        self.dtype = pyr._levels[level].dtype

    def __getitem__(self, key):
        arr = self._pyr._levels[self._level]
        parts = key if isinstance(key, tuple) else (key,)
        simple = all(isinstance(p, slice) and p.step in (None, 1) for p in parts) and len(parts) <= 2
        if not simple:
            return arr[key]
        ys = parts[0].indices(self.shape[0])
        xs = parts[1].indices(self.shape[1]) if len(parts) > 1 else (0, self.shape[1], 1)
        return self._pyr._fetch(self._level, ys[0], ys[1], xs[0], xs[1])


class Pyramid:
    """Lazy reads from a pyramidal OME-TIFF; level 0 is full resolution."""

    _tile_budget = 0

    def __init__(self, path: Path):
        self.path = Path(path)
        self._tif = tifffile.TiffFile(self.path)
        try:
            series = self._tif.series[0]
            self._levels = [zarr.open_array(series.aszarr(level=i), mode="r") for i in range(len(series.levels))]
            mpp, _ = measured_um_per_px(self._tif)
        except Exception:
            self._tif.close()
            raise
        if mpp is None:
            raise PixelSizeError(missing_pixel_size(self.path.name))
        self.um_per_px = mpp
        self._tiles = collections.OrderedDict()
        self._tile_lock = threading.Lock()
        self._tile_bytes = 0
        self._tile_budget = TILE_CACHE_MB << 20
        self.level_shapes = [tuple(int(v) for v in a.shape[:2]) for a in self._levels]
        self.height, self.width = self.level_shapes[0]
        self.n_levels = len(self._levels)

    def level(self, i: int):
        return self._levels[i]

    def level_um_per_px(self, i: int) -> float:
        return self.level_um_per_px_xy(i)[0]

    def level_um_per_px_xy(self, i: int) -> tuple[float, float]:
        """Micrometres per pixel of level I on each axis. A level that is a whole-number reduction r of level 0 with a cropped
        or padded last pixel (each size is the floor or the ceiling of the level 0 size over r) is exactly r on both axes, a
        power of two when more than one r fits; any other level is the ratio of the sizes on each axis."""
        cache = self.__dict__.setdefault("_level_scales", {})
        if i not in cache:
            h0, w0 = self.level_shapes[0]
            hk, wk = self.level_shapes[i]
            r = _whole_reduction((h0, w0), (hk, wk))
            cache[i] = (r, r) if r is not None else (w0 / wk, h0 / hk)
        sx, sy = cache[i]
        return self.um_per_px * sx, self.um_per_px * sy

    def read(self, x: int, y: int, w: int, h: int, level: int = 0) -> np.ndarray:
        """uint8 RGB (h, w, 3) in LEVEL pixel coordinates; white outside the image."""
        H, W = self.level_shapes[level]
        out = np.full((h, w, 3), 255, np.uint8)
        x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, W), min(y + h, H)
        if x1 > x0 and y1 > y0:
            out[y0 - y:y1 - y, x0 - x:x1 - x] = _rgb(self._fetch(level, y0, y1, x0, x1))
        return out

    def set_tile_cache(self, megabytes: float) -> None:
        if not hasattr(self, "_tiles"):
            return
        self._tile_budget = int(megabytes * (1 << 20))
        with self._tile_lock:
            self._tiles.clear()
            self._tile_bytes = 0

    def _decode_tile(self, level: int, ty: int, tx: int) -> np.ndarray:
        arr = self._levels[level]
        th, tw = arr.chunks[:2]
        H, W = arr.shape[:2]
        return np.asarray(arr[ty * th:min((ty + 1) * th, H), tx * tw:min((tx + 1) * tw, W)])

    def _fetch(self, level: int, y0: int, y1: int, x0: int, x1: int) -> np.ndarray:
        arr = self._levels[level]
        if self._tile_budget <= 0:
            return arr[y0:y1, x0:x1]
        th, tw = arr.chunks[:2]
        out = np.empty((y1 - y0, x1 - x0) + tuple(arr.shape[2:]), arr.dtype)
        for ty in range(y0 // th, (y1 - 1) // th + 1):
            for tx in range(x0 // tw, (x1 - 1) // tw + 1):
                key = (level, ty, tx)
                with self._tile_lock:
                    tile = self._tiles.get(key)
                    if tile is not None:
                        self._tiles.move_to_end(key)
                if tile is None:
                    tile = self._decode_tile(level, ty, tx)
                    with self._tile_lock:
                        if key not in self._tiles:
                            self._tiles[key] = tile
                            self._tile_bytes += tile.nbytes
                            while self._tile_bytes > self._tile_budget and len(self._tiles) > 1:
                                _, old = self._tiles.popitem(last=False)
                                self._tile_bytes -= old.nbytes
                ty0, tx0 = ty * th, tx * tw
                a0, a1, b0, b1 = max(y0, ty0), min(y1, ty0 + tile.shape[0]), max(x0, tx0), min(x1, tx0 + tile.shape[1])
                out[a0 - y0:a1 - y0, b0 - x0:b1 - x0] = tile[a0 - ty0:a1 - ty0, b0 - tx0:b1 - tx0]
        return out

    def level_for(self, um_per_px: float) -> int:
        """The coarsest level at least as fine as UM_PER_PX."""
        fine = [i for i in range(self.n_levels) if max(self.level_um_per_px_xy(i)) <= um_per_px * 1.001]
        return fine[-1] if fine else 0

    def read_um(self, x_um: float, y_um: float, w_um: float, h_um: float, out_w: int, out_h: int) -> np.ndarray:
        """The µm box resampled to (out_h, out_w) from the best level; white outside the image."""
        lvl = self.level_for(min(w_um / out_w, h_um / out_h))
        mx, my = self.level_um_per_px_xy(lvl)
        fx0, fy0, fx1, fy1 = x_um / mx, y_um / my, (x_um + w_um) / mx, (y_um + h_um) / my
        ix, iy = math.floor(fx0), math.floor(fy0)
        cw, ch = math.ceil(fx1) - ix + 1, math.ceil(fy1) - iy + 1
        factor = int(max(1.0, math.floor(min(w_um / out_w, h_um / out_h) / max(mx, my) + 1e-9)))
        if cw * ch <= BIG_LEVEL_PIXELS or factor == 1:
            crop = self.read(ix, iy, cw, ch, lvl)
            box = (fx0 - ix, fy0 - iy, fx1 - ix, fy1 - iy)
        else:
            crop = self._read_reduced_box(ix, iy, cw, ch, lvl, factor)
            box = ((fx0 - ix) / factor, (fy0 - iy) / factor, (fx1 - ix) / factor, (fy1 - iy) / factor)
        return np.asarray(Image.fromarray(crop).resize((out_w, out_h), Image.Resampling.LANCZOS, box=box))

    def _read_reduced_box(self, x: int, y: int, w: int, h: int, level: int, factor: int) -> np.ndarray:
        """The LEVEL pixel box averaged down by the whole FACTOR, read in bands of rows so that a box of a single-level slide
        is never held whole (white outside the image, as `read`)."""
        out = np.empty((math.ceil(h / factor), math.ceil(w / factor), 3), np.uint8)
        rows = factor * max(1, 128 // factor)

        def reduce(y0: int):
            band = self.read(x, y + y0, w, min(rows, h - y0), level)
            pad_y, pad_x = -band.shape[0] % factor, -band.shape[1] % factor
            if pad_y or pad_x:
                band = np.pad(band, ((0, pad_y), (0, pad_x), (0, 0)), mode="edge")
            small = band.reshape(band.shape[0] // factor, factor, band.shape[1] // factor, factor, 3).mean(axis=(1, 3), dtype=np.float32)
            return y0, np.rint(small).astype(np.uint8)

        for y0, small in threads.pmap(reduce, range(0, h, rows)):
            out[y0 // factor:y0 // factor + small.shape[0]] = small
        return out

    def at_resolution(self, um_per_px: float) -> np.ndarray:
        """The whole image resampled to UM_PER_PX (for masks and thumbnails), read once per pyramid in bands of whole output
        rows through the tile cache; the array is read only, and kept for reuse only when it is at most OVERVIEW_CACHE_MB."""
        key = round(float(um_per_px), 6)
        cache = self.__dict__.setdefault("_overviews", {})
        if key in cache:
            return cache[key]
        lvl = self.level_for(um_per_px)
        mx, my = self.level_um_per_px_xy(lvl)
        w = max(1, math.ceil(self.width * self.um_per_px / um_per_px))
        h = max(1, math.ceil(self.height * self.um_per_px / um_per_px))
        level = _CachedLevel(self, lvl)
        height, width = level.shape[:2]
        if height * width <= BIG_LEVEL_PIXELS or um_per_px / mx >= 2.0:
            arr, reduced_x = _read_reduced(level, mx, um_per_px)
            box = (0, 0, w * um_per_px / reduced_x, h * um_per_px / (my * reduced_x / mx))
            if box[2] > arr.shape[1] or box[3] > arr.shape[0]:
                arr = np.pad(arr, ((0, max(0, math.ceil(box[3]) - arr.shape[0])),
                                   (0, max(0, math.ceil(box[2]) - arr.shape[1])), (0, 0)), constant_values=255)
            out = np.asarray(Image.fromarray(arr).resize((w, h), Image.Resampling.BOX, box=box))
        else:
            out = self._banded_resize(level, mx, my, um_per_px, w, h)
        out.setflags(write=False)
        if out.nbytes <= OVERVIEW_CACHE_MB << 20:
            cache[key] = out
        return out

    def _banded_resize(self, level, mx: float, my: float, um_per_px: float, w: int, h: int) -> np.ndarray:
        scale, scale_y = um_per_px / mx, um_per_px / my
        height, width = level.shape[:2]
        need_w = math.ceil(w * scale)
        rows = 64
        out = np.empty((h, w, 3), np.uint8)

        def band(j0: int):
            j1 = min(j0 + rows, h)
            ya, yb = j0 * scale_y, j1 * scale_y
            iy0, iy1 = math.floor(ya), math.ceil(yb)
            slab = np.full((iy1 - iy0, need_w, 3), 255, np.uint8)
            y1, x1 = min(iy1, height), min(need_w, width)
            if y1 > iy0:
                slab[:y1 - iy0, :x1] = _rgb(level[iy0:y1, :x1])
            return j0, np.asarray(Image.fromarray(slab).resize((w, j1 - j0), Image.Resampling.BOX,
                                                               box=(0, ya - iy0, w * scale, yb - iy0)))

        for j0, part in threads.pmap(band, range(0, h, rows)):
            out[j0:j0 + part.shape[0]] = part
        return out

    def close(self) -> None:
        self._tif.close()

    def __enter__(self) -> "Pyramid":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class PlainImage(Pyramid):
    """The same reads over one image held in memory (any format tifffile, PIL or OpenCV can read), with the levels
    built by halving."""

    def __init__(self, image: np.ndarray, um_per_px: float, name: str = "image"):
        self.path = Path(name)
        self._tif = None
        levels = [_rgb(image)]
        while max(levels[-1].shape[:2]) >= TILE:
            levels.append(_half(levels[-1]))
        self._levels = levels
        self.um_per_px = float(um_per_px)
        self.level_shapes = [tuple(int(v) for v in a.shape[:2]) for a in levels]
        self.height, self.width = self.level_shapes[0]
        self.n_levels = len(levels)

    def close(self) -> None:
        return None


def _flat_pil(img: Image.Image) -> np.ndarray:
    if img.mode in ("L", "I;16", "I", "F"):
        return np.asarray(img)
    if img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info:
        rgba = img.convert("RGBA")
        ground = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return np.asarray(Image.alpha_composite(ground, rgba).convert("RGB"))
    return np.asarray(img.convert("RGB"))


def read_plain(path: Path) -> tuple[np.ndarray, float | None]:
    """The pixels of PATH as an array and its pixel size in micrometres when the file carries one."""
    path = Path(path)
    if path.suffix.lower() in (".tif", ".tiff"):
        with tifffile.TiffFile(path) as tif:
            return tif.asarray(), measured_um_per_px(tif)[0]
    try:
        with Image.open(path) as img:
            return _flat_pil(img), None
    except (OSError, ValueError):
        import cv2

        arr = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        if arr is None:
            raise ValueError(f"{path.name}: the image cannot be read; convert it to PNG, JPEG or TIFF") from None
        if arr.ndim == 3 and arr.shape[2] >= 3:
            arr = arr[..., [2, 1, 0, 3][:arr.shape[2]]]
        return arr, None


def open_plain(path: Path, um_per_px: float | None = None) -> PlainImage:
    image, found = read_plain(path)
    um = um_per_px if um_per_px is not None else found
    if um is None:
        raise PixelSizeError(missing_pixel_size(Path(path).name))
    return PlainImage(image, um, Path(path).name)


def open_pyramid(path: Path) -> Pyramid:
    return Pyramid(path)


def tile_jpeg(pyr: Pyramid | Path, z: int, x: int, y: int, size: int = SERVE_TILE,
              jpeg_level: int = SERVE_JPEG_LEVEL) -> bytes:
    """One JPEG tile at DeepZoom (Z, X, Y): z = 0 is the smallest stored level, z = n_levels - 1 full resolution.
    Edge tiles are cropped to the image, as DeepZoom serves them. IndexError outside the image."""
    if not isinstance(pyr, Pyramid):
        with open_pyramid(pyr) as p:
            return tile_jpeg(p, z, x, y, size, jpeg_level)
    if not 0 <= z < pyr.n_levels:
        raise IndexError(f"z={z} outside 0..{pyr.n_levels - 1}")
    level = pyr.n_levels - 1 - z
    H, W = pyr.level_shapes[level]
    x0, y0 = x * size, y * size
    if x < 0 or y < 0 or x0 >= W or y0 >= H:
        raise IndexError(f"tile ({x}, {y}) outside level {z} ({W}x{H})")
    tile = _rgb(pyr.level(level)[y0:min(y0 + size, H), x0:min(x0 + size, W)])
    return imagecodecs.jpeg_encode(np.ascontiguousarray(tile), level=jpeg_level)
