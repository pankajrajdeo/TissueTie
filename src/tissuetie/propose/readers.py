import csv
import gzip
import io
import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from ..hints import install_hint

SCALEFACTORS = ("tissue_hires_scalef", "tissue_lowres_scalef")
POSITION_COLUMNS = ["barcode", "in_tissue", "array_row", "array_col", "pxl_row_in_fullres", "pxl_col_in_fullres"]
SPOT_PITCH_UM = 100.0
KEYPOINT_COLUMNS = (("fixedX", "fixedY", "alignmentX", "alignmentY"), ("fixedX", "fixedY", "movingX", "movingY"))
MAX_READ_SIDE = 8000


class ReaderError(ValueError):
    pass


def _fail(path, what: str) -> ReaderError:
    return ReaderError(f"{Path(path).name}: {what}")


def read_json_text(path) -> str:
    if str(path).lower().endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8-sig") as fh:
            return fh.read()
    return Path(path).read_text()


def is_json(path) -> bool:
    return str(path).lower().removesuffix(".gz").endswith(".json")


def read_scalefactors(path: Path) -> dict:
    try:
        doc = json.loads(read_json_text(path))
    except (OSError, ValueError) as exc:
        raise _fail(path, f"the scale factors file is not readable JSON ({exc}). Use the scalefactors_json.json from the Space Ranger spatial folder.") from None
    if not isinstance(doc, dict) or not any(k in doc for k in SCALEFACTORS):
        raise _fail(path, f"has the keys {sorted(doc)[:8] if isinstance(doc, dict) else type(doc).__name__} and neither "
                          "tissue_hires_scalef nor tissue_lowres_scalef, so it is not a Space Ranger scale factors file. Use scalefactors_json.json from the spatial folder.")
    out = {k: float(v) for k, v in doc.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    bad = [k for k in SCALEFACTORS if k in out and not out[k] > 0]
    if bad:
        raise _fail(path, f"has {bad} that are not positive. Use the unedited scalefactors_json.json from Space Ranger.")
    return out


def _number(text: str) -> bool:
    try:
        float(text)
        return True
    except ValueError:
        return False


def is_gzip(path) -> bool:
    return str(path).lower().endswith(".gz")


def is_parquet(path) -> bool:
    return str(path).lower().removesuffix(".gz").endswith(".parquet")


def read_parquet(path) -> pd.DataFrame:
    if is_gzip(path):
        with gzip.open(path, "rb") as fh:
            return pd.read_parquet(io.BytesIO(fh.read()))
    return pd.read_parquet(path)


def read_table(path) -> pd.DataFrame:
    return read_parquet(path) if is_parquet(path) else pd.read_csv(path)


def _positions_layout(path: Path) -> tuple[str, list[str]]:
    opener = gzip.open(path, "rt", encoding="utf-8-sig", newline="") if is_gzip(path) else open(path, encoding="utf-8-sig", newline="")
    with opener as fh:
        row = next(csv.reader(fh), [])
    fields = [f.strip().strip('"').strip("'") for f in row]
    names = {f.lower() for f in fields}
    if len(names & set(POSITION_COLUMNS)) >= 2:
        return "a CSV with a header row (Space Ranger 2.0 and later)", fields
    if len(fields) >= 6 and all(_number(f) for f in fields[1:6]):
        return "a CSV without a header row (Space Ranger before 2.0, tissue_positions_list.csv)", fields
    return f"a CSV whose first row is {fields[:7]}", fields


def looks_like_positions(path) -> bool:
    """True when the file's first row is Space Ranger's header, or six fields of the headerless list (a barcode, an in_tissue
    of 0 or 1, and four numbers)."""
    path = Path(path)
    if is_parquet(path):
        return False
    try:
        layout, fields = _positions_layout(path)
    except (OSError, UnicodeDecodeError, csv.Error):
        return False
    return layout.startswith("a CSV with a header") or (layout.startswith("a CSV without") and fields[1] in ("0", "1"))


def read_positions(path: Path) -> pd.DataFrame:
    path = Path(path)
    try:
        if is_parquet(path):
            layout = "a parquet table (Visium HD)"
            frame = read_parquet(path)
            if "barcode" not in frame.columns and frame.index.name == "barcode":
                frame = frame.reset_index()
            frame = frame.rename(columns={c: str(c).strip().lower() for c in frame.columns})
        else:
            layout, fields = _positions_layout(path)
            if layout.startswith("a CSV with a header"):
                frame = pd.read_csv(path, encoding="utf-8-sig", dtype={0: str})
                frame = frame.rename(columns={c: str(c).strip().strip('"').strip("'").lower() for c in frame.columns})
            elif layout.startswith("a CSV without"):
                frame = pd.read_csv(path, header=None, encoding="utf-8-sig", dtype={0: str})
                if frame.shape[1] < len(POSITION_COLUMNS):
                    raise ValueError(f"{frame.shape[1]} columns")
                frame = frame.iloc[:, :len(POSITION_COLUMNS)]
                frame.columns = POSITION_COLUMNS
            else:
                raise _fail(path, f"is {layout}, which is neither Space Ranger's headerless list (barcode, in_tissue, array_row, "
                                  "array_col, pixel row, pixel column) nor its headed table. Use the tissue_positions file from "
                                  "the Space Ranger spatial folder, unedited.")
    except (OSError, ValueError) as exc:
        raise _fail(path, f"cannot be read as tissue positions ({exc}). Use tissue_positions.csv or tissue_positions.parquet from the Space Ranger spatial folder.") from None
    missing = [c for c in POSITION_COLUMNS if c not in frame.columns]
    if missing:
        raise _fail(path, f"is {layout} and lacks the columns {missing}. Use the tissue_positions file from the Space Ranger spatial folder, unedited.")
    frame = frame[POSITION_COLUMNS].copy()
    frame["barcode"] = frame["barcode"].astype(str)
    frame.attrs["layout"] = layout
    return frame.reset_index(drop=True)


def lattice_step(positions: pd.DataFrame) -> int:
    """The array_col step between neighbours in one row: 2 on the staggered Visium lattice, 1 on a Visium HD bin grid."""
    cols = positions.sort_values(["array_row", "array_col"])
    diff = cols.groupby("array_row")["array_col"].diff().dropna()
    diff = diff[diff > 0]
    if diff.empty:
        raise ReaderError("the positions hold no two spots in one array row, so the lattice cannot be read. Use the tissue positions file of the whole slide.")
    return int(diff.min())


def lattice_um_per_px(positions: pd.DataFrame, pitch_um: float | None = None, bin_size_um: float | None = None) -> float:
    """Micrometres per full-resolution pixel from the lattice. On the staggered Visium lattice spots two columns apart
    are PITCH_UM (100) apart; on a Visium HD bin grid neighbouring bins are BIN_SIZE_UM apart, which the scale factors
    state and the positions do not."""
    step = lattice_step(positions)
    if step == 1:
        if not bin_size_um:
            raise ReaderError("the positions are a square bin grid (Visium HD) and the bin size is not known. Give it with "
                              "--scalefactors FILE, the scalefactors_json.json of the same bin table, which states bin_size_um.")
        pitch, along = float(bin_size_um), 1
    else:
        pitch, along = float(pitch_um or SPOT_PITCH_UM), 2
    p = positions.set_index(["array_row", "array_col"])
    xy = p[["pxl_col_in_fullres", "pxl_row_in_fullres"]].to_numpy(float)
    index = {k: i for i, k in enumerate(p.index)}
    d = []
    for (r, c), i in index.items():
        j = index.get((r, c + along))
        if j is not None:
            d.append(float(np.hypot(*(xy[i] - xy[j]))))
    if len(d) < 10:
        raise ReaderError(f"only {len(d)} neighbouring spot pairs were found and at least 10 are needed to measure the "
                          "spot lattice. Give the reference pixel size with --reference-um-per-px or use a positions "
                          "file with more spots.")
    return pitch / float(np.median(d))


def full_resolution_um_per_px(scalefactors: dict | None, positions: pd.DataFrame) -> tuple[float, str, list[str]]:
    """Micrometres per full-resolution pixel, how it was found, and any disagreement of over 1 percent between the
    scale factors' microns_per_pixel and the lattice. The file's own microns_per_pixel is preferred."""
    sf = scalefactors or {}
    declared = sf.get("microns_per_pixel")
    notes = []
    try:
        measured = lattice_um_per_px(positions, bin_size_um=sf.get("bin_size_um"))
    except ReaderError:
        if not declared:
            raise
        measured = None
    if declared and measured and abs(declared - measured) > 0.01 * min(declared, measured):
        notes.append(f"the scale factors' microns_per_pixel is {declared:.5g} but the spot lattice gives {measured:.5g} "
                     "um per full-resolution pixel; the file's value is used")
    if declared:
        return float(declared), "microns_per_pixel", notes
    return measured, "spot lattice", notes


def reference_um_per_px(scalefactors: dict, positions: pd.DataFrame | None, image: str = "hires") -> tuple[float, str]:
    """µm per pixel of the Space Ranger hires or lowres image, and how it was found: the file's microns_per_pixel
    when it gives one, else the spot lattice, each divided by the image's scale factor."""
    scalef = scalefactors.get(f"tissue_{image}_scalef")
    if not scalef:
        raise ReaderError(f"the scale factors give no tissue_{image}_scalef. Use the scalefactors_json.json that sits "
                          f"beside the {image} image.")
    if positions is None:
        if not scalefactors.get("microns_per_pixel"):
            raise ReaderError("the reference pixel size cannot be found without the tissue positions file or a "
                              "microns_per_pixel in the scale factors. Give --reference-um-per-px or the positions file.")
        return float(scalefactors["microns_per_pixel"]) / scalef, "microns_per_pixel"
    um, how, _ = full_resolution_um_per_px(scalefactors, positions)
    return um / scalef, how


@dataclass
class Loupe:
    oligo: pd.DataFrame
    transform: np.ndarray
    fiducials: pd.DataFrame
    serial: str | None
    area: str | None


def read_loupe(path: Path) -> Loupe:
    try:
        doc = json.loads(read_json_text(path))
    except (OSError, ValueError) as exc:
        raise _fail(path, f"is not readable JSON ({exc}). Export the alignment from Loupe Browser again.") from None
    if isinstance(doc.get("oligo") if isinstance(doc, dict) else None, str):
        level = (doc.get("spot_metadata") or {}).get("bin_level")
        raise _fail(path, f"stores its spots as a bitfield (Visium HD, bin level {level}), which TissueTie does not read. "
                          "Align the image with the Space Ranger spatial folder as the reference, or drop --alignment.")
    try:
        oligo = pd.DataFrame(doc["oligo"])
        transform = np.asarray(doc["transform"], float)
    except (KeyError, TypeError, ValueError) as exc:
        raise _fail(path, f"is not a Loupe alignment file ({exc!r}). Use the alignment JSON Loupe Browser wrote.") from None
    need = {"row", "col", "imageX", "imageY"}
    if not need <= set(oligo.columns) or transform.shape != (3, 3):
        raise _fail(path, f"has no oligo list with {sorted(need)} and a 3x3 transform. Use the Loupe alignment JSON of a Visium slide, or give the transform with --alignment as an Explorer matrix.")
    if not np.isfinite(oligo[["imageX", "imageY"]].to_numpy(float)).all() or not np.isfinite(transform).all():
        raise _fail(path, "holds coordinates that are not finite numbers. Export the alignment from Loupe Browser again.")
    fid = pd.DataFrame(doc.get("fiducial") or [], columns=["imageX", "imageY", "dia"])
    return Loupe(oligo, transform, fid, doc.get("serialNumber"), doc.get("area"))


def read_explorer_matrix(path: Path) -> np.ndarray:
    try:
        m = np.loadtxt(path, delimiter=",", ndmin=2)
    except (OSError, ValueError) as exc:
        raise _fail(path, f"is not a 3x3 matrix of numbers ({exc}). Use the he_imagealignment.csv that Xenium Explorer wrote.") from None
    if m.shape != (3, 3) or not np.isfinite(m).all():
        raise _fail(path, f"holds a {m.shape[0]}x{m.shape[1] if m.ndim > 1 else 1} table and a 3x3 matrix is needed. Use the he_imagealignment.csv that Xenium Explorer wrote.")
    if not np.allclose(m[2], [0, 0, 1], atol=1e-9):
        raise _fail(path, "has a last row that is not 0, 0, 1, so it is a perspective alignment and not an affine frame. Align again in Xenium Explorer without a perspective step, or give landmark pairs instead.")
    if abs(np.linalg.det(m[:2, :2])) < 1e-12:
        raise _fail(path, "holds a singular matrix that cannot be inverted. Align again in Xenium Explorer.")
    return m


def write_explorer_matrix(path: Path, matrix: np.ndarray) -> None:
    Path(path).write_text("\n".join(",".join(repr(float(v)) for v in row) for row in matrix) + "\n")


def read_keypoints(path: Path) -> np.ndarray:
    """Rows (fixed x, fixed y, other x, other y) in pixels, from a Xenium Explorer keypoints file."""
    try:
        frame = pd.read_csv(path)
    except (OSError, ValueError) as exc:
        raise _fail(path, f"is not a keypoints CSV ({exc}). Use the keypoints file that Xenium Explorer wrote.") from None
    for names in KEYPOINT_COLUMNS:
        if set(names) <= set(frame.columns):
            out = frame[list(names)].to_numpy(float)
            break
    else:
        raise _fail(path, f"has the columns {list(frame.columns)} and {list(KEYPOINT_COLUMNS[0])} are needed. Use the keypoints file that Xenium Explorer wrote.")
    if len(out) < 3 or not np.isfinite(out).all():
        raise _fail(path, f"holds {len(out)} keypoint pairs and at least 3 finite pairs are needed. Place more keypoints in Xenium Explorer.")
    return out


def downsample(arr: np.ndarray, max_side: int) -> tuple[np.ndarray, int]:
    """ARR reduced by the whole factor STEP that brings its longer side to at most MAX_SIDE, by the mean of each STEP by STEP
    block of the rows and columns that fill whole blocks: output pixel i covers input pixels i*STEP to (i+1)*STEP - 1, so
    the origin is unchanged and the pixel size is STEP times the input's on both axes. Returns the image and STEP."""
    import cv2

    step = int(np.ceil(max(arr.shape[:2]) / max_side))
    if step <= 1:
        return arr, 1
    h, w = (arr.shape[0] // step) * step, (arr.shape[1] // step) * step
    if not h or not w:
        return arr[::step, ::step], step
    small = cv2.resize(np.ascontiguousarray(arr[:h, :w]), (w // step, h // step), interpolation=cv2.INTER_AREA)
    return small.reshape(small.shape[0], small.shape[1], *arr.shape[2:]), step


def read_image(path: Path, max_side: int = MAX_READ_SIDE) -> tuple[np.ndarray, float]:
    """uint8 grey (H, W) or RGB (H, W, 3) from a PNG, JPEG or TIFF, reduced by a whole factor so its longer side is at
    most MAX_SIDE; returns the image and the reduction (pixel size multiplier)."""
    path = Path(path)
    try:
        if path.suffix.lower() in (".tif", ".tiff"):
            return _read_tiff(path, max_side)
        from PIL import Image

        with Image.open(path) as img:
            factor = max(1, int(np.ceil(max(img.size) / max_side)))
            if factor > 1:
                img = img.reduce(factor)
            from ..pyramid import _flat_pil

            arr = _flat_pil(img)
    except (OSError, ValueError) as exc:
        raise _fail(path, f"cannot be read as an image ({exc}). Convert it to PNG, JPEG or TIFF and run again.") from None
    return _to_uint8(arr), float(factor)


def _read_tiff(path: Path, max_side: int) -> tuple[np.ndarray, float]:
    import tifffile

    with tifffile.TiffFile(path) as tif:
        levels = list(tif.series[0].levels)
        size = lambda lv: max(lv.shape[lv.axes.index("Y")], lv.shape[lv.axes.index("X")])
        pick = next((lv for lv in levels if size(lv) <= max_side), levels[-1])
        arr, axes = pick.asarray(), pick.axes
        factor = size(levels[0]) / size(pick)
    if arr.ndim > 3 or not {"Y", "X"} <= set(axes):
        raise ReaderError(f"{path.name}: the TIFF has axes {axes}, which are not an image or a channel stack. Export one plane or one RGB image and run again.")
    if arr.ndim == 3:
        arr = np.moveaxis(arr, [i for i, a in enumerate(axes) if a not in "YX"][0], -1)
        arr = arr[..., 0] if arr.shape[2] not in (3, 4) else arr
    arr, step = downsample(arr, max_side)
    return _to_uint8(arr), float(factor * step)


def _to_uint8(arr: np.ndarray) -> np.ndarray:
    arr = np.asarray(arr)
    if arr.ndim == 3 and arr.shape[2] == 4:
        from ..pyramid import _rgb

        arr = _rgb(arr)
    if arr.dtype == np.uint8:
        return arr
    a = arr.astype(np.float32)
    lo, hi = np.percentile(a, [0.5, 99.5])
    return np.clip((a - lo) / max(hi - lo, 1e-6) * 255.0, 0, 255).astype(np.uint8)


def read_experiment_xenium(path: Path) -> dict:
    """The pixel size of the Xenium morphology image (micrometres per pixel) and the software version, from experiment.xenium."""
    try:
        doc = json.loads(Path(path).read_text())
        size = float(doc["pixel_size"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise _fail(path, f"has no readable pixel_size ({exc!r}). Give the Xenium image's pixel size with --reference-um-per-px.") from None
    if not size > 0:
        raise _fail(path, f"states a pixel_size of {size}, which is not positive. Give --reference-um-per-px.")
    return {"pixel_size_um": size, "software": doc.get("analysis_sw_version"), "run": doc.get("run_name")}


def file_pixel_sizes(path: Path) -> dict[str, float]:
    """The pixel sizes a TIFF declares, by source; empty for other formats and unreadable files."""
    if Path(path).suffix.lower() not in (".tif", ".tiff"):
        return {}
    import tifffile

    from ..pyramid import PixelSizeError, pixel_sizes

    try:
        with tifffile.TiffFile(path) as tif:
            return pixel_sizes(tif)
    except (OSError, ValueError, PixelSizeError):
        return {}


HDF5_SIGNATURE = b"\x89HDF\r\n\x1a\n"
MAX_NAMES = 6


def is_hdf5(path) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(len(HDF5_SIGNATURE)) == HDF5_SIGNATURE
    except OSError:
        return False


def _names(names) -> str:
    names = sorted(names)
    return ", ".join(names[:MAX_NAMES]) + (f" and {len(names) - MAX_NAMES} more" if len(names) > MAX_NAMES else "")


@dataclass
class Container:
    xy: np.ndarray
    notes: list
    unit: str | None = None
    scalefactors: dict | None = None
    positions: pd.DataFrame | None = None
    library: str | None = None


MICROMETRE_NAMES = ("um", "micron", "microns", "micrometer", "micrometers", "micrometre", "micrometres", "\u00b5m", "\u03bcm")
PIXEL_NAMES = ("px", "pixel", "pixels")
NO_PIXEL_SIZE = ("states that its coordinates are in pixels and not how large a pixel is. Give --coordinate-um-per-px, the "
                 "micrometres per pixel, or a CSV or parquet table with x and y in micrometres.")


def unit_named(text) -> str | None:
    if isinstance(text, bytes):
        text = text.decode(errors="replace")
    word = str(text).strip().lower()
    return "um" if word in MICROMETRE_NAMES else "px" if word in PIXEL_NAMES else None


def _column(group, name: str):
    node = group.get(name)
    return None if node is None or not hasattr(node, "shape") or node.ndim != 1 else np.asarray(node[...])


def _anndata_visium(path: Path, f, library: str, xy: np.ndarray) -> Container:
    import h5py

    node = f["uns"]["spatial"][library]["scalefactors"]
    sf = {k: float(v[()]) for k, v in node.items() if isinstance(v, h5py.Dataset) and v.shape == ()
          and np.issubdtype(v.dtype, np.number)}
    rows, cols = _column(f["obs"], "array_row"), _column(f["obs"], "array_col")
    inside = _column(f["obs"], "in_tissue")
    notes = [f"{path.name}: AnnData library {library!r}: obsm/spatial taken as full-resolution pixels of the Space Ranger image, "
             "because uns/spatial/{}/scalefactors exists.".replace("{}", library)]
    if rows is None or cols is None or len(rows) != len(xy):
        if not sf.get("microns_per_pixel"):
            raise _fail(path, f"holds Visium scale factors for {library!r} but neither microns_per_pixel nor array_row and "
                              "array_col in obs, so the pixel size cannot be found. Give the Space Ranger spatial folder.")
        return Container(xy, notes, "px", sf, None, library)
    index = _column(f["obs"], "_index")
    names = np.arange(len(xy)).astype(str) if index is None or len(index) != len(xy) else np.array(
        [v.decode() if isinstance(v, bytes) else str(v) for v in index])
    frame = pd.DataFrame({"barcode": names, "in_tissue": 1 if inside is None else inside.astype(int),
                          "array_row": rows.astype(int), "array_col": cols.astype(int),
                          "pxl_row_in_fullres": xy[:, 1], "pxl_col_in_fullres": xy[:, 0]})
    return Container(xy, notes, "px", sf, frame, library)


def read_anndata(path: Path, library: str | None = None) -> Container:
    """Positions from obsm/spatial of an AnnData .h5ad file. When uns/spatial/LIBRARY/scalefactors exists (scanpy and squidpy
    Visium) the positions are full-resolution pixels and the scale factors come with them; otherwise the unit is the one the
    file's obsm/spatial states, or None."""
    path = Path(path)
    try:
        import h5py
    except ImportError:
        raise _fail(path, f"is an HDF5 file and reading it needs h5py. Install it with {install_hint('h5ad')}.") from None
    try:
        with h5py.File(path, "r") as f:
            keys = sorted(f["obsm"].keys()) if "obsm" in f else []
            counts = [k for k, v in f.items() if isinstance(v, h5py.Group) and {"barcodes", "indptr"} <= set(v.keys())]
            if counts and not {"obs", "obsm"} & set(f.keys()):
                raise _fail(path, f"is a 10x Cell Ranger count matrix (HDF5 with the group {counts[0]!r}), which holds counts for "
                                  "barcodes and features and no positions, so it cannot be placed on an image. Give the Space "
                                  "Ranger spatial folder or its tissue_positions table, which carry the positions.")
            if not {"obs", "obsm", "X"} & set(f.keys()):
                raise _fail(path, "is an HDF5 file but not an AnnData object (it has no obs, obsm or X), so no cell or spot "
                                  "positions can be read from it. Give a CSV or parquet table with x and y in micrometres, or "
                                  "the Space Ranger or Xenium folder.")
            if "spatial" not in keys:
                held = f"obsm holds {', '.join(keys)}" if keys else "obsm is empty"
                raise _fail(path, f"is an AnnData object and holds no spatial coordinates ({held}, no 'spatial'), so it cannot be "
                                  "placed on an image. Give the Space Ranger or Xenium output folder, or a CSV or parquet table "
                                  "with x and y in micrometres.")
            node = f["obsm"]["spatial"]
            if not isinstance(node, h5py.Dataset) or node.ndim != 2 or node.shape[1] < 2:
                raise _fail(path, "has an obsm/spatial that is not a table with one row of at least two coordinates per "
                                  "observation. Give a CSV or parquet table with x and y in micrometres.")
            xy = np.asarray(node[:, :2], float)
            stated = unit_named(node.attrs.get("unit", node.attrs.get("units", "")))
            libraries = sorted(k for k, v in (f["uns"]["spatial"].items() if "uns" in f and "spatial" in f["uns"] else [])
                               if isinstance(v, h5py.Group) and "scalefactors" in v)
            if library is not None and libraries and library not in libraries:
                raise _fail(path, f"has no library named {library!r} in uns/spatial; it has {_names(libraries)}. Name one of "
                                  "them with --table.")
            if len(libraries) > 1 and library is None:
                raise _fail(path, f"has several libraries in uns/spatial ({_names(libraries)}). Name the library with --table.")
            chosen = library if library is not None else (libraries[0] if libraries else None)
            visium = None if chosen is None else _anndata_visium(path, f, chosen, xy)
    except ReaderError:
        raise
    except (OSError, KeyError, ValueError, TypeError) as exc:
        raise _fail(path, f"is an HDF5 file that cannot be read as AnnData ({type(exc).__name__}). Give a CSV or parquet table "
                          "with x and y in micrometres.") from None
    xy, notes = _finite(xy, path)
    if visium is not None:
        keep = np.isfinite(visium.xy).all(axis=1)
        if visium.positions is not None:
            visium.positions = visium.positions[keep].reset_index(drop=True)
        visium.xy, visium.notes = xy, visium.notes + notes
        return visium
    return Container(xy, [f"{path.name}: AnnData, {len(xy)} positions read from obsm/spatial.", *notes], stated)


def _finite(xy: np.ndarray, path: Path) -> tuple[np.ndarray, list[str]]:
    ok = np.isfinite(xy).all(axis=1)
    if ok.sum() < 3:
        raise _fail(path, f"holds {int(ok.sum())} positions with finite coordinates and at least 3 are needed. Give a table "
                          "of cell or spot positions in micrometres.")
    notes = [] if ok.all() else [f"{path.name}: {int((~ok).sum())} positions without finite coordinates were left out."]
    return xy[ok], notes


def is_spatialdata(path) -> bool:
    path = Path(path)
    if path.is_dir():
        return path.name.lower().endswith(".zarr") or ((path / "tables").is_dir() and (path / "zarr.json").is_file()) \
            or ((path / "tables").is_dir() and (path / ".zgroup").is_file())
    return path.is_file() and path.suffix.lower() == ".zip" and zipfile.is_zipfile(path)


def _zarr_root(path: Path):
    import zarr

    if path.is_dir():
        return zarr.open_group(str(path), mode="r")
    with zipfile.ZipFile(path) as z:
        hit = next((m for m in map(re.compile(r"^(.*?)tables/").match, z.namelist()) if m), None)
    if hit is None:
        raise _fail(path, "is a zip archive with no SpatialData tables folder. Give the .zarr folder or .zarr.zip of a "
                          "SpatialData object, or a CSV or parquet table with x and y in micrometres.")
    return zarr.open_group(zarr.storage.ZipStore(path, mode="r"), mode="r", path=hit.group(1).strip("/"))


def _scales(transforms) -> tuple[list, list]:
    found, unknown = [], []
    for t in transforms or []:
        kind = t.get("type") if isinstance(t, dict) else None
        if kind == "sequence":
            f, u = _scales(t.get("transformations"))
            found += f
            unknown += u
        elif kind == "scale":
            found.append([float(v) for v in t["scale"]])
        elif kind != "identity":
            unknown.append(str(kind))
    return found, unknown


def _element_frame(root, tables, name: str) -> tuple[tuple[float, float], str | None, list[str]]:
    """The x and y factors from the table's coordinates to the global coordinate system, the unit the element's axes state, and the
    transformation types that were not applied, from the element the table annotates."""
    meta = dict(tables[name].attrs).get("spatialdata_attrs") or {}
    region = meta.get("region")
    region = region[0] if isinstance(region, list) and len(region) == 1 else region
    element = next((root[k][region] for k in ("labels", "shapes", "points", "images")
                    if isinstance(region, str) and k in root and region in root[k]), None)
    if element is None:
        return (1.0, 1.0), None, []
    attrs = dict(element.attrs)
    ms = (attrs.get("multiscales") or [{}])[0]
    transforms = attrs.get("coordinateTransformations") or ms.get("coordinateTransformations") or []
    axes = ms.get("axes") or attrs.get("axes") or []
    names = [a.get("name") if isinstance(a, dict) else a for a in axes]
    units = {unit_named(a.get("unit")) for a in axes if isinstance(a, dict) and a.get("name") in ("x", "y")} - {None}
    scales, unknown = _scales([t for t in transforms if isinstance(t, dict) and (t.get("output") or {}).get("name", "global") == "global"])
    fx = fy = 1.0
    for sc in scales:
        named = dict(zip(names, sc)) if len(names) == len(sc) else {}
        fx *= named.get("x", sc[-1])
        fy *= named.get("y", sc[-2] if len(sc) > 1 else sc[-1])
    return (fx, fy), (units.pop() if len(units) == 1 else None), unknown


def read_spatialdata(path: Path, table: str | None = None) -> Container:
    """Cell centroids from tables/NAME/obsm/spatial of a SpatialData zarr folder or .zarr.zip. With several tables that hold
    spatial coordinates the one asked for with TABLE is used, else the only one whose name says cells and not nuclei, else
    the read is refused with the names. A scale transformation of the annotated element to the global system is applied, and
    the unit its axes state is returned; None when no unit is stated."""
    path = Path(path)
    try:
        root = _zarr_root(path)
        tables = root["tables"] if "tables" in root else None
        held = [] if tables is None else sorted(k for k in tables.group_keys()
                                                  if "obsm" in tables[k] and "spatial" in tables[k]["obsm"])
        if not held:
            raise _fail(path, "is a zarr container whose tables hold no obsm/spatial, so no cell positions can be read from "
                              "it. Give a CSV or parquet table with x and y in micrometres.")
        rule = ""
        if table is not None:
            if table not in held:
                raise _fail(path, f"has no table named {table!r} with spatial coordinates; it has {_names(held)}. Name one of "
                                  "them with --table.")
            name = table
        elif len(held) == 1:
            name = held[0]
        else:
            cells = [k for k in held if "cell" in k.lower() and "nucle" not in k.lower()]
            if len(cells) != 1:
                raise _fail(path, f"has several tables with spatial coordinates ({_names(held)}) and none is the one cells "
                                  "table. Name the table with --table.")
            name = cells[0]
            rule = f", the only one of {_names(held)} whose name says cells and not nuclei"
        arr = np.asarray(tables[name]["obsm"]["spatial"][...], float)
        factor, unit, unknown = _element_frame(root, tables, name)
    except ReaderError:
        raise
    except Exception as exc:
        raise _fail(path, f"cannot be read as a SpatialData container ({type(exc).__name__}). Give the .zarr folder or "
                          ".zarr.zip of a SpatialData object, or a CSV or parquet table with x and y in micrometres.") from None
    if arr.ndim != 2 or arr.shape[1] < 2:
        raise _fail(path, f"table {name!r} has an obsm/spatial that is not one row of at least two coordinates per cell. Give "
                          "a CSV or parquet table with x and y in micrometres.")
    xy, notes = _finite(arr[:, :2], path)
    notes.insert(0, f"{path.name}: SpatialData table {name!r} used{rule}; {len(xy)} positions read from its obsm/spatial.")
    if factor != (1.0, 1.0):
        xy = xy * np.asarray(factor)
        shown = f"{factor[0]:.5g}" if factor[0] == factor[1] else f"{factor[0]:.5g} in x and {factor[1]:.5g} in y"
        notes.append(f"{path.name}: the element table {name!r} annotates carries a scale transformation to the global "
                     f"coordinate system and its factor {shown} was applied.")
    if unknown:
        notes.append(f"{path.name}: the element carries a {', '.join(unknown)} transformation that is not applied.")
        unit = None
    return Container(xy, notes, unit)
