import hashlib
import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

from .pyramid import Pyramid

PADDING = 40
WHITE = 220


@dataclass(frozen=True)
class TissueSettings:
    um_per_px: float = 4.0
    porous: bool = False
    chroma_floor: float = 10.0
    chroma_ceil: float = 30.0
    median_um: float = 0.0
    min_object_um2: float = 500.0
    close_um: float = 8.0
    max_hole_um2: float = 2_000.0
    min_tissue_um2: float = 20_000.0
    min_tissue_share: float = 0.5
    tile_chroma: float = 15.0
    min_judged_share: float = 0.1
    blur_abs: float = 15.0
    blur_rel: float = 0.25
    fold_gray: float = 100.0
    fold_chroma: float = 40.0
    fold_radius_um: float = 6.0
    fold_share: float = 0.1
    pen_hue: tuple[float, float] = (70.0, 235.0)
    pen_saturation: float = 0.35
    pen_share: float = 0.05

    @classmethod
    def from_description(cls, detection: dict | None) -> "TissueSettings":
        detection = dict(detection or {})
        base = POROUS if detection.pop("porous", False) else cls()
        if "pen_hue" in detection:
            detection["pen_hue"] = tuple(detection["pen_hue"])
        return replace(base, **detection)

    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()[:12]


POROUS = TissueSettings(um_per_px=2.0, porous=True, chroma_ceil=20.0, close_um=40.0, max_hole_um2=100_000.0)


@dataclass
class TissueMask:
    mask: np.ndarray
    um_per_px: float
    chroma_threshold: float
    settings: TissueSettings

    def save(self, path: Path) -> None:
        np.savez_compressed(path, mask=self.mask, um_per_px=self.um_per_px, chroma_threshold=self.chroma_threshold,
                            settings=json.dumps(asdict(self.settings)))

    @classmethod
    def load(cls, path: Path) -> "TissueMask":
        with np.load(path) as z:
            s = json.loads(str(z["settings"]))
            s["pen_hue"] = tuple(s["pen_hue"])
            return cls(z["mask"], float(z["um_per_px"]), float(z["chroma_threshold"]), TissueSettings(**s))

    @property
    def area_um2(self) -> float:
        return float(self.mask.sum()) * self.um_per_px ** 2


def _spread(rgb: np.ndarray) -> np.ndarray:
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    if rgb.dtype == np.uint8:
        return np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    a = rgb.astype(np.int16)
    return a.max(axis=-1) - a.min(axis=-1)


def _max3(rgb: np.ndarray) -> np.ndarray:
    return np.maximum(np.maximum(rgb[..., 0], rgb[..., 1]), rgb[..., 2])


def _min3(rgb: np.ndarray) -> np.ndarray:
    return np.minimum(np.minimum(rgb[..., 0], rgb[..., 1]), rgb[..., 2])


def chroma(rgb: np.ndarray) -> np.ndarray:
    return _spread(rgb).astype(np.float32)


def _otsu(values: np.ndarray) -> float:
    return _otsu_histogram(np.histogram(values, bins=256, range=(0, 256))[0])


def _otsu_histogram(hist: np.ndarray) -> float:
    edges = np.arange(257, dtype=float)
    w0 = np.cumsum(hist)
    w1 = w0[-1] - w0
    m = np.cumsum(hist * edges[:-1])
    mu0 = m / np.maximum(w0, 1)
    mu1 = (m[-1] - m) / np.maximum(w1, 1)
    return float(edges[int(np.argmax(w0 * w1 * (mu0 - mu1) ** 2))])


SMALL_RADIUS = 8.0
BAND_ROWS = 1024


def _disk(r: float) -> np.ndarray:
    k = int(np.floor(r))
    yy, xx = np.mgrid[-k:k + 1, -k:k + 1]
    return xx ** 2 + yy ** 2 <= r ** 2


def _distance(m: np.ndarray) -> np.ndarray:
    import cv2

    return cv2.distanceTransform(np.ascontiguousarray(m, np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)


def _within(m: np.ndarray, r: float, source: bool) -> np.ndarray:
    height, halo = m.shape[0], int(np.ceil(r)) + 1
    out = np.empty(m.shape, bool)
    for y0 in range(0, height, BAND_ROWS):
        y1 = min(y0 + BAND_ROWS, height)
        lo, hi = max(y0 - halo, 0), min(y1 + halo, height)
        band = m[lo:hi] if source else ~m[lo:hi]
        d = _distance(band)[y0 - lo:y1 - lo]
        out[y0:y1] = d > r if source else d <= r
    return out


def _morph(m: np.ndarray, r: float, grow: bool) -> np.ndarray:
    k = _disk(r)
    try:
        import cv2
    except ImportError:
        if grow:
            return ndimage.binary_dilation(m, structure=k)
        return ndimage.binary_erosion(m, structure=k, border_value=1)
    src, kernel = np.ascontiguousarray(m, np.uint8), k.astype(np.uint8)
    if grow:
        return cv2.dilate(src, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0).astype(bool)
    return cv2.erode(src, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=1).astype(bool)


def dilate(m: np.ndarray, r: float) -> np.ndarray:
    if r <= 0 or not m.any() or m.all():
        return m
    if r <= SMALL_RADIUS:
        return _morph(m, r, True)
    return _within(m, r, False)


def erode(m: np.ndarray, r: float) -> np.ndarray:
    if r <= 0 or not m.any() or m.all():
        return m
    if r <= SMALL_RADIUS:
        return _morph(m, r, False)
    return _within(m, r, True)


def _box(m: np.ndarray, pad: int = 1) -> tuple[slice, slice] | None:
    rows, cols = np.flatnonzero(m.any(axis=1)), np.flatnonzero(m.any(axis=0))
    if not len(rows):
        return None
    return (slice(max(int(rows[0]) - pad, 0), int(rows[-1]) + 1 + pad), slice(max(int(cols[0]) - pad, 0), int(cols[-1]) + 1 + pad))


def fill_holes(m: np.ndarray) -> np.ndarray:
    try:
        import cv2
    except ImportError:
        return ndimage.binary_fill_holes(m)
    m = np.asarray(m, bool)
    box = _box(m)
    if box is None:
        return m.copy()
    sub = m[box]
    n, lab = cv2.connectedComponents(np.ascontiguousarray(~sub, np.uint8), connectivity=4, ltype=cv2.CV_32S)
    outside = np.zeros(n, bool)
    outside[np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))] = True
    outside[0] = False
    out = m.copy()
    out[box] = ~outside[lab]
    return out


def _components(m: np.ndarray) -> tuple[int, np.ndarray, np.ndarray]:
    import cv2

    n, lab, stats, _ = cv2.connectedComponentsWithStats(np.ascontiguousarray(m, np.uint8), connectivity=4, ltype=cv2.CV_32S)
    return n - 1, lab, stats[:, cv2.CC_STAT_AREA]


def _drop_small(m: np.ndarray, min_px: float) -> np.ndarray:
    box = _box(m, 0)
    if box is None:
        return m
    n, lab, sizes = _components(m[box])
    if n == 0:
        return m
    keep = sizes >= min_px
    keep[0] = False
    out = np.zeros(m.shape, bool)
    out[box] = keep[lab]
    return out


def _fill_holes(m: np.ndarray, max_px: float) -> np.ndarray:
    box = _box(m)
    if box is None:
        return m
    sub = m[box]
    n, lab, sizes = _components(~sub)
    if n == 0:
        return m
    border = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    fill = sizes <= max_px
    fill[0] = False
    fill[border] = False
    out = m.copy()
    out[box] = sub | fill[lab]
    return out


def stained(rgb: np.ndarray, threshold: float) -> np.ndarray:
    """Pixels carrying stain: chroma at or above THRESHOLD, neither white background nor black padding."""
    return (_spread(rgb) >= threshold) & (_max3(rgb) > PADDING) & ~(_min3(rgb) > WHITE + 25)


def _stain_mask(image: np.ndarray, um_per_px: float, settings: TissueSettings = TissueSettings()) -> tuple[np.ndarray, np.ndarray, float]:
    height = image.shape[0]
    bands = [(y, min(y + BAND_ROWS, height)) for y in range(0, height, BAND_ROWS)]
    valid = np.empty(image.shape[:2], bool)
    hist = np.zeros(256, np.int64)
    for y0, y1 in bands:
        valid[y0:y1] = _max3(image[y0:y1]) > PADDING
        hist += np.histogram(_spread(image[y0:y1])[valid[y0:y1]], bins=256, range=(0, 256))[0]
    thr = float(np.clip(_otsu_histogram(hist) if valid.any() else settings.chroma_floor,
                        settings.chroma_floor, settings.chroma_ceil))
    k = max(3, int(round(settings.median_um / um_per_px)) | 1) if settings.median_um > 0 else 0
    m = np.empty(image.shape[:2], bool)
    for y0, y1 in bands:
        if k:
            lo, hi = max(y0 - k // 2, 0), min(y1 + k // 2, height)
            m[y0:y1] = stained(ndimage.median_filter(image[lo:hi], size=(k, k, 1))[y0 - lo:y1 - lo], thr)
        else:
            m[y0:y1] = stained(image[y0:y1], thr)
    return m, valid, thr


def _clean(m: np.ndarray, valid: np.ndarray, thr: float, um_per_px: float, settings: TissueSettings) -> TissueMask:
    px2 = um_per_px ** 2
    m = _drop_small(m, settings.min_object_um2 / px2)
    r = settings.close_um / um_per_px
    m = erode(dilate(m, r), r) & valid
    m = _fill_holes(m, settings.max_hole_um2 / px2)
    m = _drop_small(m, settings.min_tissue_um2 / px2)
    return TissueMask(m, um_per_px, thr, settings)


def detect_tissue(image: np.ndarray, um_per_px: float, settings: TissueSettings = TissueSettings()) -> TissueMask:
    """Tissue mask of IMAGE, an RGB array already at SETTINGS.um_per_px (= UM_PER_PX).

    Stained pixels by chroma (Otsu, clamped to the settings' floor and ceiling), small debris dropped, a closing of
    close_um and holes up to max_hole_um2 filled, then components under min_tissue_um2 dropped. The porous setting
    closes and fills at the scale of airspaces so porous tissue counts as tissue.
    """
    return _clean(*_stain_mask(image, um_per_px, settings), um_per_px, settings)


def find_tissue(pyr: Pyramid, settings: TissueSettings = TissueSettings()) -> TissueMask:
    image = pyr.at_resolution(settings.um_per_px)
    m, valid, thr = _stain_mask(image, settings.um_per_px, settings)
    del image
    return _clean(m, valid, thr, settings.um_per_px, settings)


HE_MIN_BACKGROUND = 150.0
HE_MIN_OD = 0.05
HE_MAX_BROWN = 0.5
HE_CHECK_VERSION = 2


def he_check(image: np.ndarray, tissue: "TissueMask") -> dict:
    """Is a low-resolution image chemical H&E? Brightfield background (bright glass outside the tissue), stain inside
    the tissue in haematoxylin and eosin optical density, and stained pixels pink to purple rather than brown. Fluorescence (dark
    background) and immunostains fail; virtual H&E cannot be told apart from colour alone."""
    from .stain import hed

    valid = image.max(axis=-1) > PADDING
    inside = tissue.mask & valid
    outside = ~tissue.mask & valid
    out = {"version": HE_CHECK_VERSION,
           "background": float(np.median(image[outside].mean(axis=-1))) if outside.any() else None}
    if not inside.any():
        return {**out, "ok": False, "reason": "no tissue found"}
    px = image[inside].astype(np.int16)
    c = hed(px.astype(np.uint8))
    h, e = (float(v) for v in c[:, :2].mean(axis=0))
    brown = float((px[:, 2] < px[:, 1] - 10).mean())
    out.update(h_od=round(h, 4), e_od=round(e, 4), brown_share=round(brown, 4))
    if out["background"] is not None and out["background"] < HE_MIN_BACKGROUND:
        return {**out, "ok": False, "reason": "dark background: not a brightfield stain (fluorescence?)"}
    if h < HE_MIN_OD and e < HE_MIN_OD:
        return {**out, "ok": False, "reason": "too little haematoxylin and eosin inside the tissue"}
    if brown > HE_MAX_BROWN:
        return {**out, "ok": False, "reason": "most stained pixels are brown (blue below green): an immunostain, "
                                              "not H&E"}
    return {**out, "ok": True}


def polygon_mask(shape: tuple[int, int], um_per_px: float, polygons_um) -> np.ndarray:
    """Polygons given as (N, 2) arrays of (x_um, y_um), rasterised on a grid of SHAPE at UM_PER_PX."""
    img = Image.new("1", (shape[1], shape[0]), 0)
    draw = ImageDraw.Draw(img)
    for poly in polygons_um:
        pts = [(float(x) / um_per_px, float(y) / um_per_px) for x, y in np.asarray(poly, float)]
        if len(pts) >= 3:
            draw.polygon(pts, fill=1, outline=1)
    return np.asarray(img, bool)


def _hue_saturation(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    a = rgb.astype(np.float32) / 255.0
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mx, mn = a.max(axis=-1), a.min(axis=-1)
    d = np.where(mx - mn == 0, 1e-6, mx - mn)
    h = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60.0
    s = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
    return h, s, mx


def quality_scores(tile: np.ndarray, um_per_px: float, settings: TissueSettings = TissueSettings()) -> dict:
    """Raw scores of one tile image: blur (variance of the Laplacian over stained pixels; NaN when too little stain),
    fold share (dark saturated pixels after an opening wider than a nucleus), pen share (ink hues)."""
    st = stained(tile, settings.tile_chroma)
    gray = tile.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    share = float(st.mean())
    blur = float(ndimage.laplace(gray)[st].var()) if share >= settings.min_judged_share else float("nan")
    dark = (gray < settings.fold_gray) & (chroma(tile) >= settings.fold_chroma) & (tile.max(axis=-1) > PADDING)
    r = settings.fold_radius_um / um_per_px
    fold = float(dilate(erode(dark, r), r).mean()) if dark.any() else 0.0
    h, s, v = _hue_saturation(tile)
    lo, hi = settings.pen_hue
    pen = float(((h >= lo) & (h <= hi) & (s >= settings.pen_saturation) & (tile.max(axis=-1) > PADDING)).mean())
    return {"stained_share": share, "blur_score": blur, "fold_share": fold, "pen_share": pen}


def quality_flags(scores, settings: TissueSettings = TissueSettings()):
    """q_blur, q_fold, q_pen from a frame of quality_scores rows of one section. Blur is judged against an absolute
    floor and against a share of the section's median, so a locally blurred patch in a sharp section is caught."""
    blur = scores["blur_score"]
    median = float(np.nanmedian(blur)) if blur.notna().any() else float("nan")
    limit = max(settings.blur_abs, settings.blur_rel * median) if np.isfinite(median) else settings.blur_abs
    return {"q_blur": (blur < limit).fillna(False).astype(bool),
            "q_fold": scores["fold_share"] >= settings.fold_share,
            "q_pen": scores["pen_share"] >= settings.pen_share}


def save_overlay(pyr: Pyramid, tissue: TissueMask, path: Path, *, um_per_px: float = 4.0, tiles=None,
                 tile_um: float = 112.0) -> None:
    """A thumbnail with the tissue outline (green) and, given TILES, flagged tiles (red), excluded none."""
    thumb = pyr.at_resolution(um_per_px)
    h, w = thumb.shape[:2]
    m = np.asarray(Image.fromarray(tissue.mask).resize((w, h), Image.Resampling.NEAREST), bool)
    edge = m & ~erode(m, 1.0)
    out = thumb.copy()
    out[dilate(edge, 0.6)] = (0, 200, 0)
    img = Image.fromarray(out)
    if tiles is not None and len(tiles):
        draw = ImageDraw.Draw(img)
        s = tile_um / um_per_px
        for t in tiles.itertuples(index=False):
            x, y = t.x_um / um_per_px, t.y_um / um_per_px
            flagged = bool(t.q_blur or t.q_fold or t.q_pen)
            draw.rectangle([x, y, x + s, y + s], outline=(220, 0, 0) if flagged else (40, 40, 220))
    img.save(path)
