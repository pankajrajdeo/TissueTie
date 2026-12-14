import numpy as np
import cv2
from scipy import ndimage as ndi

import common as C

MIN_AREA_UM2 = 10.0
MAX_AREA_UM2 = 300.0
_cache = {}


def _centroids(labels, base_um):
    ids = np.unique(labels)
    ids = ids[ids > 0]
    if len(ids) == 0:
        return np.zeros((0, 2)), np.zeros(0)
    area = np.bincount(labels.ravel())[ids].astype(np.float64) * base_um ** 2
    com = np.array(ndi.center_of_mass(np.ones(labels.shape, np.uint8), labels, ids))
    xy = com[:, ::-1] + 0.5
    ok = (area >= MIN_AREA_UM2) & (area <= MAX_AREA_UM2)
    return xy[ok], area[ok]


def otsu_h(rgb, base_um):
    from skimage.filters import threshold_otsu
    from skimage.measure import label, regionprops
    h = cv2.GaussianBlur(C.hematoxylin(rgb), (0, 0), 1.5)
    tissue = rgb.min(2) < 235
    if tissue.sum() < 2000:
        return np.zeros((0, 2)), np.zeros(0)
    m = ((h > threshold_otsu(h[tissue])) & tissue).astype(np.uint8)
    lab = label(m)
    rp = [r for r in regionprops(lab) if 40 <= r.area <= 700]
    if not rp:
        return np.zeros((0, 2)), np.zeros(0)
    return np.array([r.centroid[::-1] for r in rp]) + 0.5, np.array([r.area * base_um ** 2 for r in rp])


def adaptive_peak(rgb, base_um, sigma_um=1.2, min_dist_um=2.5, pct=60.0):
    from skimage.feature import peak_local_max
    h = cv2.GaussianBlur(C.hematoxylin(rgb), (0, 0), sigma_um / base_um)
    thr = float(np.percentile(h, pct))
    pk = peak_local_max(h, min_distance=max(1, int(round(min_dist_um / base_um))), threshold_abs=thr, exclude_border=False)
    out = []
    for y, x in pk:
        dx = dy = 0.0
        if 0 < x < h.shape[1] - 1:
            a, b, c = h[y, x - 1], h[y, x], h[y, x + 1]
            d = a - 2 * b + c
            dx = 0.5 * (a - c) / d if abs(d) > 1e-12 else 0.0
        if 0 < y < h.shape[0] - 1:
            a, b, c = h[y - 1, x], h[y, x], h[y + 1, x]
            d = a - 2 * b + c
            dy = 0.5 * (a - c) / d if abs(d) > 1e-12 else 0.0
        out.append((x + float(np.clip(dx, -1, 1)) + 0.5, y + float(np.clip(dy, -1, 1)) + 0.5))
    return np.array(out).reshape(-1, 2), np.full(len(out), np.nan)


def stardist_he(rgb, base_um):
    from csbdeep.utils import normalize
    from stardist.models import StarDist2D
    if "sd" not in _cache:
        _cache["sd"] = StarDist2D.from_pretrained("2D_versatile_he")
    up = 2.0 if base_um > 0.3 else 1.0
    img = cv2.resize(rgb, None, fx=up, fy=up, interpolation=cv2.INTER_LINEAR) if up != 1 else rgb
    lab, det = _cache["sd"].predict_instances(normalize(img, 1, 99.8, axis=(0, 1)), n_tiles=(4, 4, 1), verbose=False)
    return _scaled(lab, base_um / up, up)


def _scaled(lab, px_um, up):
    xy, a = _centroids(lab, px_um)
    return xy / up, a


def cellpose_sam(rgb, base_um):
    from cellpose import models
    if "cpsam" not in _cache:
        _cache["cpsam"] = models.CellposeModel(gpu=True, pretrained_model="cpsam")
    lab = _cache["cpsam"].eval(rgb, diameter=14.0, batch_size=16)[0]
    return _centroids(lab, base_um)


def cellpose_nuclei(rgb, base_um):
    from cellpose import models
    if "cpn" not in _cache:
        _cache["cpn"] = models.CellposeModel(gpu=True, model_type="nuclei")
    h = C.hematoxylin(rgb)
    g = C.norm_u8(h, 1, 99.5, clahe=False)
    lab = _cache["cpn"].eval(g, diameter=None, channels=[0, 0], batch_size=16)[0]
    return _centroids(lab, base_um)


def instanseg_brightfield(rgb, base_um):
    from instanseg import InstanSeg
    if "is" not in _cache:
        _cache["is"] = InstanSeg("brightfield_nuclei", verbosity=0)
    out = _cache["is"].eval_medium_image(rgb, pixel_size=base_um)
    if isinstance(out, (tuple, list)):
        out = out[0]
    lab = np.asarray(out.cpu() if hasattr(out, "cpu") else out).squeeze().astype(np.int64)
    return _centroids(lab, base_um)


REGISTRY = {
    "otsu_h": otsu_h,
    "adaptive_peak": adaptive_peak,
    "stardist_he": stardist_he,
    "cellpose_sam": cellpose_sam,
    "cellpose_nuclei": cellpose_nuclei,
    "instanseg_brightfield": instanseg_brightfield,
}
