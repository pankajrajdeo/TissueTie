import threading

import numpy as np
from scipy import fft as sp_fft
from scipy import ndimage

from .. import cost, threads
from ..stain import FeatureSettings
from ..pyramid import Pyramid
from ..tissue import PADDING, TissueMask

WINDOW_UM = 160.0
NUCLEUS_UM_PER_PX = 0.5
REFINE_SEARCH_UM = 80.0
REFINE_WINDOWS = 24
SHIFT_Z = 3.5
MIN_SHIFT_WINDOWS = 3
MIN_AFFINE_WINDOWS = 8
NOISE_WINDOWS = 64
NOISE_QUANTILE = 0.25
_FLOOR_LOCK = threading.RLock()
FIT, HELD_OUT, SELECT, REPORT = 0, 1, 2, 3
PARTS = {"fit": FIT, "select": SELECT, "report": REPORT, "unseen": HELD_OUT}


def in_part(cx, cy, part):
    """Whether the window with grid indices (CX, CY) belongs to PART: the checkerboard colour FIT or HELD_OUT, or
    HELD_OUT split into SELECT and REPORT by a pattern that runs along the diagonals of that colour and changes every
    second window, so a stripe or a patch of any direction meets all three sets; None is every window."""
    cx, cy = np.asarray(cx, np.int64), np.asarray(cy, np.int64)
    colour = (cx + cy) % 2
    if part is None:
        return np.ones(colour.shape, bool)
    if part == FIT:
        return colour == 0
    if part == HELD_OUT:
        return colour == 1
    u, v = (cx + cy - 1) // 2, (cx - cy - 1) // 2
    return (colour == 1) & (((u + v // 2) % 2) == (0 if part == SELECT else 1))


def set_name(cx: int, cy: int) -> str:
    return "fit" if in_part(cx, cy, FIT) else "report" if in_part(cx, cy, REPORT) else "select"


def detect_nuclei(img: np.ndarray, um_per_px: float, s: FeatureSettings = FeatureSettings()) -> np.ndarray:
    """Nucleus centroids (x then y) in pixel-edge coordinates: the centre of pixel i is i + 0.5. The red-minus-green
    optical density is smoothed at nucleus scale, the local background is removed, and the maxima that stand above
    contrast_z robust standard deviations of the window's own residual are kept; every length is in micrometres."""
    import cv2

    if img.dtype == np.uint8:
        table = -np.log10(np.maximum(np.arange(256, dtype=np.float32), 1.0) / 255.0)
        h = table[img[..., 0]] - s.green_weight * table[img[..., 1]]
    else:
        rg = -np.log10(np.maximum(img[..., :2].astype(np.float32), 1.0) / 255.0)
        h = rg[..., 0] - s.green_weight * rg[..., 1]
    pad = img.max(axis=-1) <= PADDING
    h[pad] = 0
    blur = lambda a, sigma: cv2.GaussianBlur(a, (2 * int(4.0 * sigma + 0.5) + 1,) * 2, sigma, borderType=cv2.BORDER_REFLECT)
    dog = blur(h, s.blob_um / um_per_px) - blur(h, s.background_um / um_per_px)
    noise = 1.4826 * np.median(np.abs(dog - np.median(dog)))
    size = 2 * int(round(s.separation_um / um_per_px)) + 1
    reach = max(1, int(round(s.glass_margin_um / um_per_px)))
    yy, xx = np.mgrid[-reach:reach + 1, -reach:reach + 1]
    diamond = (np.abs(yy) + np.abs(xx) <= reach).astype(np.uint8)
    glass = cv2.dilate((img.min(axis=-1) > s.glass_level).astype(np.uint8), diamond).astype(bool)
    peak = (dog == cv2.dilate(dog, np.ones((size, size), np.uint8))) & (dog > s.contrast_z * noise) & ~glass & ~pad
    y, x = np.nonzero(peak)
    return np.c_[x + 0.5, y + 0.5]


def scale_responses(img: np.ndarray, um_per_px: float, s: FeatureSettings = FeatureSettings()) -> tuple[list, np.ndarray]:
    """The scale-normalised Laplacian of Gaussian (sigma squared times minus the Laplacian of the smoothed red-minus-green
    optical density, Lindeberg 1998) at each scale of `s.scales_um`, and the padding mask."""
    import cv2

    if img.dtype == np.uint8:
        table = -np.log10(np.maximum(np.arange(256, dtype=np.float32), 1.0) / 255.0)
        h = table[img[..., 0]] - s.green_weight * table[img[..., 1]]
    else:
        rg = -np.log10(np.maximum(img[..., :2].astype(np.float32), 1.0) / 255.0)
        h = rg[..., 0] - s.green_weight * rg[..., 1]
    pad = img.max(axis=-1) <= PADDING
    h[pad] = 0
    out = []
    for sigma_um in s.scales_um:
        sigma = sigma_um / um_per_px
        smooth = cv2.GaussianBlur(h, (2 * int(4.0 * sigma + 0.5) + 1,) * 2, sigma, borderType=cv2.BORDER_REFLECT)
        out.append(-sigma * sigma * cv2.Laplacian(smooth, cv2.CV_32F, ksize=1, borderType=cv2.BORDER_REFLECT))
    return out, pad


def _mad(a: np.ndarray) -> float:
    return float(1.4826 * np.median(np.abs(a - np.median(a))))


def detect_nuclei_multiscale(img: np.ndarray, um_per_px: float, s: FeatureSettings = FeatureSettings(),
                             floors: tuple | None = None) -> np.ndarray:
    """Nucleus centroids (x then y, pixel-edge coordinates) as maxima in scale space. Each scale's response is divided by
    its robust standard deviation over the window, at most `s.noise_cap` times that scale's section floor (FLOORS) when
    given, so a window full of nuclei is not held to a threshold its own nuclei raised and no scale fires more readily
    than another; a detection is a maximum over the separation distance that is at least as high at the neighbouring
    scales and stands above contrast_z. Detections closer than the separation keep the highest."""
    import cv2
    from scipy import spatial

    resp, pad = scale_responses(img, um_per_px, s)
    stack = []
    for k, r in enumerate(resp):
        noise = _mad(r)
        if floors is not None:
            noise = min(noise, s.noise_cap * floors[k])
        stack.append(r / max(noise, 1e-12))
    size = 2 * int(round(s.separation_um / um_per_px)) + 1
    reach = max(1, int(round(s.glass_margin_um / um_per_px)))
    yy, xx = np.mgrid[-reach:reach + 1, -reach:reach + 1]
    diamond = (np.abs(yy) + np.abs(xx) <= reach).astype(np.uint8)
    glass = cv2.dilate((img.min(axis=-1) > s.glass_level).astype(np.uint8), diamond).astype(bool)
    points, heights = [], []
    for k, z in enumerate(stack):
        peak = (z == cv2.dilate(z, np.ones((size, size), np.uint8))) & (z > s.contrast_z) & ~glass & ~pad
        if k > 0:
            peak &= z >= stack[k - 1]
        if k < len(stack) - 1:
            peak &= z >= stack[k + 1]
        y, x = np.nonzero(peak)
        points.append(np.c_[x + 0.5, y + 0.5])
        heights.append(z[y, x])
    points, heights = np.vstack(points), np.concatenate(heights)
    if len(points) < 2:
        return points
    tree = spatial.cKDTree(points)
    keep = np.ones(len(points), bool)
    for i in np.argsort(-heights, kind="stable"):
        if keep[i]:
            for j in tree.query_ball_point(points[i], s.separation_um / um_per_px):
                if j != i and heights[j] <= heights[i]:
                    keep[j] = False
    return points[keep]


def section_noise_floors(pyr: Pyramid, s: FeatureSettings = FeatureSettings()) -> tuple | None:
    """For each scale, the first quartile of the response's robust standard deviation over at most NOISE_WINDOWS windows of
    a fixed lattice across the section that are at least half tissue (None when the section has no such window)."""
    with _FLOOR_LOCK:
        if "_noise_floors" in pyr.__dict__:
            return pyr.__dict__["_noise_floors"]
        um, w = NUCLEUS_UM_PER_PX, WINDOW_UM
        nx, ny = max(1, int(pyr.width * pyr.um_per_px // w)), max(1, int(pyr.height * pyr.um_per_px // w))
        order = np.random.default_rng(0).permutation(nx * ny)[:4 * NOISE_WINDOWS]

        def one(k):
            x0, y0 = (int(k) % nx) * w, (int(k) // nx) * w
            img = pyr.read_um(x0, y0, w, w, int(w / um), int(w / um))
            resp, pad = scale_responses(img, um, s)
            if ((img.min(axis=-1) <= s.glass_level) & ~pad).mean() < 0.5:
                return None
            return [_mad(r) for r in resp]

        with cost.stage("noise_floor"):
            rows = [r for r in threads.pmap(one, list(order)) if r is not None][:NOISE_WINDOWS]
        floors = tuple(float(v) for v in np.quantile(np.array(rows), NOISE_QUANTILE, axis=0)) if rows else None
        pyr.__dict__["_noise_floors"] = floors
        return floors


def _density(points: np.ndarray, size: int, sigma: float) -> np.ndarray:
    img = np.zeros((size, size), np.float32)
    f = np.floor(points).astype(int)
    t = points - f
    for ox, oy, w in ((0, 0, (1 - t[:, 0]) * (1 - t[:, 1])), (1, 0, t[:, 0] * (1 - t[:, 1])),
                      (0, 1, (1 - t[:, 0]) * t[:, 1]), (1, 1, t[:, 0] * t[:, 1])):
        x, y = f[:, 0] + ox, f[:, 1] + oy
        ok = (x >= 0) & (x < size) & (y >= 0) & (y < size)
        np.add.at(img, (y[ok], x[ok]), w[ok].astype(np.float32))
    return ndimage.gaussian_filter(img, sigma)


def _correlation(a: np.ndarray, b: np.ndarray, search: int) -> np.ndarray:
    """The cross-correlation of A and B over shifts of +-SEARCH: entry [iy, ix] scores moving B by (ix - SEARCH,
    iy - SEARCH) onto A."""
    fa, fb = sp_fft.rfft2(a - a.mean()), sp_fft.rfft2(b - b.mean())
    cc = sp_fft.irfft2(fa * np.conj(fb), s=a.shape)
    lag = np.arange(-search, search + 1)
    return cc[np.ix_(lag % a.shape[0], lag % a.shape[1])]


def _peak(win: np.ndarray, search: int) -> tuple[float, float]:
    """The location of the highest value of WIN (relative to its centre), refined by a parabola through each axis
    unless the peak is on the border."""
    if win.max() == win.min():
        return 0.0, 0.0
    iy, ix = np.unravel_index(int(np.argmax(win)), win.shape)
    fx, fy = float(ix), float(iy)
    if 0 < ix < win.shape[1] - 1:
        a, b, c = win[iy, ix - 1], win[iy, ix], win[iy, ix + 1]
        d = a - 2 * b + c
        fx += 0.5 * (a - c) / d if d < 0 else 0.0
    if 0 < iy < win.shape[0] - 1:
        a, b, c = win[iy - 1, ix], win[iy, ix], win[iy + 1, ix]
        d = a - 2 * b + c
        fy += 0.5 * (a - c) / d if d < 0 else 0.0
    return fx - search, fy - search


def _shift(a: np.ndarray, b: np.ndarray, search: int) -> tuple[float, float, float]:
    """(dx, dy) that best moves B onto A within +-SEARCH (sub-pixel), and the peak's z-score."""
    win = _correlation(a, b, search)
    dx, dy = _peak(win, search)
    z = float((win.max() - win.mean()) / (win.std() + 1e-9))
    return dx, dy, z


def _windows(cells_img: np.ndarray, tissue: TissueMask, n: int, seed: int,
             part: int | None = None) -> list[tuple[float, float]]:
    """Up to N windows of WINDOW_UM among the densest in-tissue ones; PART (FIT, HELD_OUT, SELECT or REPORT) keeps one
    set of windows, so a fit on one set is measured on another."""
    w = WINDOW_UM
    if len(cells_img) == 0:
        return []
    c = np.floor(cells_img / w).astype(int)
    keys, counts = np.unique(c, axis=0, return_counts=True)
    if part is not None:
        keep = in_part(keys[:, 0], keys[:, 1], part)
        keys, counts = keys[keep], counts[keep]
    m = tissue.mask
    inside = []
    for (cx, cy), k in zip(keys, counts):
        ys, xs = int((cy + 0.5) * w / tissue.um_per_px), int((cx + 0.5) * w / tissue.um_per_px)
        if 0 <= ys < m.shape[0] and 0 <= xs < m.shape[1] and m[ys, xs]:
            inside.append((k, cx, cy))
    if not inside:
        return []
    inside.sort(reverse=True)
    top = inside[:max(n, len(inside) // 2)]
    rng = np.random.default_rng(seed)
    pick = rng.choice(len(top), size=min(n, len(top)), replace=False)
    return [(top[i][1] * w, top[i][2] * w) for i in sorted(pick)]


def _he_nuclei(pyr: Pyramid, x0: float, y0: float, margin: float) -> np.ndarray:
    cache = pyr.__dict__.setdefault("_he_nuclei", {})
    key = (round(x0, 3), round(y0, 3), margin)
    if key not in cache:
        um, big = NUCLEUS_UM_PER_PX, WINDOW_UM + 2 * margin
        with cost.stage("he_nuclei_read"):
            img = pyr.read_um(x0 - margin, y0 - margin, big, big, int(big / um), int(big / um))
        with cost.stage("he_nuclei_detect"):
            cache[key] = detect_nuclei(img, um) * um + [x0 - margin, y0 - margin]
    return cache[key]


def _he_nuclei_multiscale(pyr: Pyramid, x0: float, y0: float, margin: float) -> np.ndarray:
    cache = pyr.__dict__.setdefault("_he_nuclei_multiscale", {})
    key = (round(x0, 3), round(y0, 3), margin)
    if key not in cache:
        um, big = NUCLEUS_UM_PER_PX, WINDOW_UM + 2 * margin
        floors = section_noise_floors(pyr)
        with cost.stage("he_nuclei_read"):
            img = pyr.read_um(x0 - margin, y0 - margin, big, big, int(big / um), int(big / um))
        with cost.stage("he_nuclei_detect_multiscale"):
            cache[key] = detect_nuclei_multiscale(img, um, floors=floors) * um + [x0 - margin, y0 - margin]
    return cache[key]


def window_shifts(pyr: Pyramid, points_img: np.ndarray, tissue: TissueMask, *, seed: int = 0,
                  part: int | None = FIT, search_um: float = REFINE_SEARCH_UM, n: int = REFINE_WINDOWS) -> np.ndarray:
    """Rows (centre x, centre y, dx, dy, z): per window, the shift that best moves the window's own landmarks onto
    the H&E nuclei around it (density cross-correlation, 1 µm grid)."""
    rows = []
    chosen = list(_windows(points_img, tissue, n, seed, part))
    threads.pmap(lambda w: _he_nuclei(pyr, w[0], w[1], search_um), chosen)
    for x0, y0 in chosen:
        big = WINDOW_UM + 2 * search_um
        nuc = _he_nuclei(pyr, x0, y0, search_um)
        core = (points_img[:, 0] >= x0) & (points_img[:, 0] < x0 + WINDOW_UM) & \
               (points_img[:, 1] >= y0) & (points_img[:, 1] < y0 + WINDOW_UM)
        pts = points_img[core]
        if len(nuc) < 5 or len(pts) < 5:
            continue
        origin = [x0 - search_um, y0 - search_um]
        da = _density(nuc - origin, int(big), 2.0)
        db = _density(pts - origin, int(big), 2.0)
        dx, dy, z = _shift(da, db, int(search_um))
        rows.append((x0 + WINDOW_UM / 2, y0 + WINDOW_UM / 2, dx, dy, z))
    return np.array(rows, float).reshape(-1, 5)


def refinements(rows: np.ndarray) -> list[tuple[str, np.ndarray]]:
    """Corrections (3x3, image µm -> image µm) from window shifts: the median translation, and an affine fitted to
    the shifts (one pass dropping windows far from the first fit)."""
    ok = rows[rows[:, 4] >= SHIFT_Z] if len(rows) else rows
    if len(ok) < MIN_SHIFT_WINDOWS:
        return []
    t = np.eye(3)
    t[:2, 2] = np.median(ok[:, 2:4], axis=0)
    out = [("translation", t)]
    if len(ok) >= MIN_AFFINE_WINDOWS:
        a = np.c_[ok[:, :2], np.ones(len(ok))]
        coef, *_ = np.linalg.lstsq(a, ok[:, 2:4], rcond=None)
        res = np.hypot(*(a @ coef - ok[:, 2:4]).T)
        keep = res <= max(3 * float(np.median(res)), 2.0)
        if keep.sum() >= MIN_AFFINE_WINDOWS:
            coef, *_ = np.linalg.lstsq(a[keep], ok[keep, 2:4], rcond=None)
        d = np.eye(3)
        d[:2] += coef.T
        out.append(("affine", d))
    return out
