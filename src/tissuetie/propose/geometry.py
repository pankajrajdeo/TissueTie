import numpy as np
from PIL import Image

from ..tissue import _drop_small, dilate, erode, fill_holes

DIHEDRAL = {"identity": ((1, 0), (0, 1)), "flip_x": ((-1, 0), (0, 1)), "flip_y": ((1, 0), (0, -1)),
            "rot90": ((0, -1), (1, 0)), "rot180": ((-1, 0), (0, -1)), "rot270": ((0, 1), (-1, 0)),
            "transpose": ((0, 1), (1, 0)), "antitranspose": ((0, -1), (-1, 0))}


def occupancy(points_img: np.ndarray, shape: tuple[int, int], um_per_px: float, radius_um: float,
              settings=None) -> np.ndarray:
    """The area a layer occupies, built like the tissue mask: closing, all holes filled, small parts dropped."""
    out = np.zeros(shape, bool)
    p = np.floor(points_img / um_per_px).astype(int)
    ok = (p[:, 0] >= 0) & (p[:, 0] < shape[1]) & (p[:, 1] >= 0) & (p[:, 1] < shape[0])
    if not ok.any():
        return out
    r = radius_um / um_per_px
    reach = int(np.ceil(2 * r)) + 3
    y0, y1 = max(int(p[ok, 1].min()) - reach, 0), min(int(p[ok, 1].max()) + reach + 1, shape[0])
    x0, x1 = max(int(p[ok, 0].min()) - reach, 0), min(int(p[ok, 0].max()) + reach + 1, shape[1])
    m = np.zeros((y1 - y0, x1 - x0), bool)
    m[p[ok, 1] - y0, p[ok, 0] - x0] = True
    m = fill_holes(erode(dilate(m, r), r))
    if settings is not None:
        m = _drop_small(m, settings.min_tissue_um2 / um_per_px ** 2)
    out[y0:y1, x0:x1] = m
    return out


def _filled(mask: np.ndarray, um_per_px: float, radius_um: float) -> np.ndarray:
    r = radius_um / um_per_px
    return fill_holes(erode(dilate(mask, r), r))


def _resample(mask: np.ndarray, factor: float) -> np.ndarray:
    h, w = max(1, round(mask.shape[0] * factor)), max(1, round(mask.shape[1] * factor))
    return np.asarray(Image.fromarray(mask.astype(np.uint8) * 255).resize((w, h), Image.Resampling.BOX)) >= 128
