import numpy as np
from scipy.spatial import cKDTree

from ..transforms import apply_transform, base_matrix, pack_support

from ..offsets import NEIGHBOUR_RADIUS_UM
from ..tissue import TissueMask
from .geometry import _filled, _resample
from .nucleus_density import SHIFT_Z, WINDOW_UM

apply = apply_transform

WARP_SEARCH_UM = 40.0
WARP_WINDOWS = 400
MIN_WARP_WINDOWS = 12
WARP_FOLDS = 5
WARP_SMOOTHING = (0.0, 1e1, 1e2, 1e3, 1e4, 1e5)
WARP_NEIGHBOURS = 6
WARP_K_MAD = 3.0
WARP_FLOOR_UM = 3.0
WARP_TRIM_ITER = 5
WARP_MAX_STRAIN = 0.1
WARP_CV_SLACK_UM = 0.1
WARP_SUPPORT_UM = 16.0
LARGE_WARP_SHARE = 0.25


def _cv_smoothing(c: np.ndarray, d: np.ndarray, seed: int) -> tuple[float, dict]:
    from scipy.interpolate import RBFInterpolator

    fold = np.random.default_rng(seed).integers(0, WARP_FOLDS, len(c))
    errors = {}
    for lam in WARP_SMOOTHING:
        err = []
        for k in range(WARP_FOLDS):
            tr, te = fold != k, fold == k
            if te.any() and tr.sum() >= MIN_WARP_WINDOWS // 2:
                f = RBFInterpolator(c[tr], d[tr], kernel="thin_plate_spline", smoothing=lam)
                err.append(np.hypot(*(f(c[te]) - d[te]).T))
        if err:
            errors[lam] = float(np.median(np.concatenate(err)))
    return min(errors, key=errors.get), errors


def robust_controls(c: np.ndarray, d: np.ndarray, search_um: float = WARP_SEARCH_UM) -> tuple:
    """Window shifts kept for a warp: none on the search boundary (a peak there is a cut-off, not a shift), and none
    that disagrees with the median of its WARP_NEIGHBOURS nearest kept neighbours by more than WARP_K_MAD robust
    deviations (at least WARP_FLOOR_UM), iterated; independent of the smoothing."""
    edge = (np.abs(d) >= search_um - 0.5).any(axis=1)
    c, d = c[~edge], d[~edge]
    keep = np.ones(len(c), bool)
    for _ in range(WARP_TRIM_ITER):
        idx = np.flatnonzero(keep)
        if len(idx) <= WARP_NEIGHBOURS:
            break
        _, nb = cKDTree(c[idx]).query(c, k=WARP_NEIGHBOURS + 1)
        med = np.empty_like(d)
        for i, row in enumerate(nb):
            near = [idx[j] for j in row if idx[j] != i][:WARP_NEIGHBOURS]
            med[i] = np.median(d[near], axis=0)
        dev = np.hypot(*(d - med).T)
        limit = max(WARP_K_MAD * 1.4826 * float(np.median(dev[keep])), WARP_FLOOR_UM)
        new = dev <= limit
        if (new == keep).all():
            break
        keep = new
    return c[keep], d[keep], {"on_boundary": int(edge.sum()), "disagreed_with_neighbours": int((~keep).sum())}


def _max_strain(c: np.ndarray, d: np.ndarray, lam: float) -> float:
    from scipy.interpolate import RBFInterpolator

    f, h = RBFInterpolator(c, d, kernel="thin_plate_spline", smoothing=lam), WINDOW_UM / 8
    jx = (f(c + [h, 0]) - f(c - [h, 0])) / (2 * h)
    jy = (f(c + [0, h]) - f(c - [0, h])) / (2 * h)
    return float(max(np.linalg.norm(np.stack([jx, jy], axis=2), ord=2, axis=(1, 2))))


def warp_candidate(rows: np.ndarray, seed: int = 0, search_um: float = WARP_SEARCH_UM) -> dict | None:
    """A thin-plate spline displacement field (image µm) through robust window shifts (`robust_controls`). Its
    smoothing is the smoothest whose cross-validated error over the windows is within WARP_CV_SLACK_UM of the best
    among those whose largest strain stays under WARP_MAX_STRAIN; None with too few valid windows or when no smoothing meets the bound."""
    ok = rows[rows[:, 4] >= SHIFT_Z] if len(rows) else rows
    if len(ok) < MIN_WARP_WINDOWS:
        return None
    c, d, trimmed = robust_controls(ok[:, :2], ok[:, 2:4], search_um)
    if len(c) < MIN_WARP_WINDOWS:
        return None
    _, errors = _cv_smoothing(c, d, seed)
    strain = {lam: _max_strain(c, d, lam) for lam in errors}
    admissible = [lam for lam in errors if strain[lam] <= WARP_MAX_STRAIN]
    if not admissible:
        return None
    best = min(errors[lam] for lam in admissible)
    lam = max(x for x in admissible if errors[x] <= best + WARP_CV_SLACK_UM)
    return {"kind": "thin_plate_spline", "controls": c.round(3).tolist(), "shifts": d.round(3).tolist(),
            "smoothing": lam, "decay_um": NEIGHBOUR_RADIUS_UM, "fitted": {"windows": int(len(rows)), "valid": int(len(ok)), "kept": int(len(c)),
                                         **trimmed, "max_strain": round(strain[lam], 4),
                                         "cv_median_um": {f"{k:g}": round(v, 3) for k, v in errors.items()},
                                         "search_um": search_um, "window_um": WINDOW_UM}}


def warp_support(tissue: TissueMask) -> dict:
    """Where a warp is constrained: the tissue mask closed and filled (air spaces count as tissue), on a
    WARP_SUPPORT_UM grid; padding and glass are outside."""
    filled = _filled(tissue.mask, tissue.um_per_px, tissue.settings.close_um)
    return pack_support(_resample(filled, tissue.um_per_px / WARP_SUPPORT_UM), WARP_SUPPORT_UM)


def warp_effect(record: dict, layer_xy: np.ndarray) -> dict:
    """How far a warp moves the landmarks beyond the affine part of its own field."""
    base = apply(base_matrix(record), layer_xy)
    disp = apply({**record, "post": None}, layer_xy) - base
    w = record["warp"]
    c, sh = np.asarray(w["controls"], float), np.asarray(w["shifts"], float)
    coef, *_ = np.linalg.lstsq(np.c_[c, np.ones(len(c))], sh, rcond=None)
    rest = disp - np.c_[base, np.ones(len(base))] @ coef
    mag = np.hypot(*rest.T)
    return {"moved_over_5um_share": round(float((mag > 5).mean()), 4) if len(mag) else 0.0,
            "max_nonaffine_um": round(float(mag.max()), 2) if len(mag) else 0.0,
            "max_displacement_um": round(float(np.hypot(*disp.T).max()), 2) if len(disp) else 0.0,
            "large_warp": bool(len(mag) and (mag > 5).mean() > LARGE_WARP_SHARE)}
