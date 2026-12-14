import numpy as np
import cv2


def density_image(xy_um, w, extent_um=None):
    xy = np.asarray(xy_um, float)
    rng = np.random.default_rng(0)
    s = xy[rng.choice(len(xy), min(len(xy), 2000), replace=False)]
    d = np.hypot(s[:, None, 0] - s[None, :, 0], s[:, None, 1] - s[None, :, 1])
    np.fill_diagonal(d, np.inf)
    sigma_um = 0.7 * float(np.median(d.min(axis=1)))
    sigma_px = max(sigma_um / w, 1.0)
    if extent_um is None:
        extent_um = (float(xy[:, 0].max()) + 4 * sigma_um + w, float(xy[:, 1].max()) + 4 * sigma_um + w)
    W, H = int(np.ceil(extent_um[0] / w)), int(np.ceil(extent_um[1] / w))
    ix = np.clip((xy[:, 0] / w).astype(int), 0, W - 1)
    iy = np.clip((xy[:, 1] / w).astype(int), 0, H - 1)
    h = np.zeros((H, W), np.float32)
    np.add.at(h, (iy, ix), 1.0)
    h = cv2.GaussianBlur(h, (0, 0), sigma_px)
    hi = np.percentile(h[h > 0], 99.5) if (h > 0).any() else 1.0
    out = np.clip(h / hi, 0, 1)
    return (out * 65535).astype(np.uint16), {"sigma_um": sigma_um, "w_um": w}
