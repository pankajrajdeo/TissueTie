import numpy as np
from scipy.spatial import cKDTree

from ..transforms import base_matrix

from ..tissue import TissueMask
from .geometry import DIHEDRAL, _filled, _resample, occupancy

COARSE_MIN_UM = 8.0
COARSE_MAX_PX = 384
ORIENTATION_TEXT = {"identity": "unchanged", "flip_x": "mirrored left to right", "flip_y": "mirrored top to bottom",
                    "rot90": "turned a quarter", "rot180": "turned a half", "rot270": "turned three quarters",
                    "transpose": "mirrored along the main diagonal", "antitranspose": "mirrored along the other diagonal"}


def coarse_candidates(layer_xy: np.ndarray, tissue: TissueMask, start: np.ndarray,
                      scales=(1.0,)) -> list[dict]:
    start = base_matrix(start)
    """Each mirror or quarter turn (on top of START's linear part) at each scale, placed by the translation whose
    layer footprint best overlaps the filled tissue mask (IoU over an FFT cross-correlation at a coarse grid)."""
    if len(layer_xy) < 20:
        return []
    um = max(COARSE_MIN_UM, tissue.um_per_px, max(tissue.mask.shape) * tissue.um_per_px / COARSE_MAX_PX)
    nn, _ = cKDTree(layer_xy).query(layer_xy, k=2)
    radius = float(max(2.0 * np.median(nn[:, 1]), 2 * um, tissue.settings.close_um))
    ref = _resample(_filled(tissue.mask, tissue.um_per_px, radius), tissue.um_per_px / um)
    out = []
    for name, d in DIHEDRAL.items():
        for s in scales:
            lin = s * np.asarray(d, float) @ start[:2, :2]
            q = layer_xy @ lin.T
            lo = q.min(axis=0)
            shape = tuple(int(np.ceil(v / um)) + 2 for v in (q - lo).max(axis=0)[::-1])
            if shape[0] * shape[1] > 16 * ref.size:
                continue
            occ = occupancy(q - lo, shape, um, radius)
            H, W = occ.shape[0] + ref.shape[0], occ.shape[1] + ref.shape[1]
            fa, fb = np.fft.rfft2(occ.astype(float), (H, W)), np.fft.rfft2(ref.astype(float), (H, W))
            inter = np.fft.irfft2(fb * np.conj(fa), (H, W))
            iou = inter / np.maximum(occ.sum() + ref.sum() - inter, 1)
            iy, ix = np.unravel_index(int(np.argmax(iou)), iou.shape)
            oy, ox = (iy if iy < ref.shape[0] else iy - H), (ix if ix < ref.shape[1] else ix - W)
            m = np.eye(3)
            m[:2, :2] = lin
            m[:2, 2] = -lo + np.array([ox, oy]) * um
            out.append({"name": f"{name}@{s:g}", "family": "orientation" if name != "identity" else
                        ("scale" if s != 1.0 else "translation"), "transform": {"matrix": m.tolist()},
                        "orientation": name, "scale": float(s), "coarse_iou": round(float(iou.max()), 4),
                        "coarse_um": round(um, 2)})
    return sorted(out, key=lambda c: -c["coarse_iou"])


def scale_candidates(declared: float | None, measured: float | None) -> list[float]:
    """1, and the ratios a mis-read pixel size would leave between layer and image µm."""
    out = [1.0]
    if declared and measured and abs(declared / measured - 1) > 0.005:
        out += [measured / declared, declared / measured]
    return out
