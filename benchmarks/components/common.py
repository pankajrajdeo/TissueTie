import json, os
import numpy as np
import cv2

import sections as S

NUC_P90_UM = 3.0
GATE_UM = 8.0
WIDE_GATE_UM = 28.0
EXCESS = 0.1


def load_json(p):
    return json.load(open(p))


def pyramid_meta(ds, slide):
    m = load_json("%s/%s/pyramids/%s.json" % (S.W, ds, slide))
    return m["build"]["base_um_per_px"], (m["build"]["width_px"], m["build"]["height_px"])


def open_slide(ds, slide):
    import openslide
    return openslide.OpenSlide("%s/%s/pyramids/%s.tif" % (S.W, ds, slide))


def read_he(ds, slide, um):
    sl = open_slide(ds, slide)
    base, _ = pyramid_meta(ds, slide)
    bl = 0
    for i, ds_ in enumerate(sl.level_downsamples):
        if base * ds_ <= um * 1.01:
            bl = i
    lw, lh = sl.level_dimensions[bl]
    img = np.array(sl.read_region((0, 0), bl, (lw, lh)).convert("RGB"))
    lum = base * sl.level_downsamples[bl]
    f = lum / um
    if abs(f - 1) > 1e-6:
        img = cv2.resize(img, (max(1, int(round(lw * f))), max(1, int(round(lh * f)))), interpolation=cv2.INTER_AREA)
    return img, lum * lw / img.shape[1]


def read_window(sl, x_px, y_px, w_px, h_px):
    return np.array(sl.read_region((int(x_px), int(y_px)), 0, (int(w_px), int(h_px))).convert("RGB"))


def hematoxylin(rgb):
    from skimage.color import rgb2hed
    return rgb2hed(rgb)[..., 0].astype(np.float32)


def norm_u8(a, lo=1.0, hi=99.5, clahe=True, mask=None):
    a = a.astype(np.float32)
    v = a[mask] if mask is not None and mask.any() else a.ravel()
    l, h = np.percentile(v, lo), np.percentile(v, hi)
    a = ((a - l) / (h - l + 1e-6)).clip(0, 1)
    a = (255 * a).astype(np.uint8)
    if clahe:
        a = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(a)
    return a


def resample(img, f):
    if abs(f - 1) < 1e-6:
        return img
    h, w = img.shape[:2]
    return cv2.resize(img, (max(1, int(round(w * f))), max(1, int(round(h * f)))), interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)


def to3(M):
    M = np.asarray(M, np.float64)
    return M if M.shape == (3, 3) else np.vstack([M, [0, 0, 1]])


def apply(M, xy):
    M = to3(M)
    xy = np.asarray(xy, np.float64)
    return xy @ M[:2, :2].T + M[:2, 2]


def similarity(scale=1.0, deg=0.0, t=(0.0, 0.0), about=(0.0, 0.0), flip=False):
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    R = np.array([[c, -s], [s, c]]) * scale
    F = np.diag([-1.0, 1.0]) if flip else np.eye(2)
    A = R @ F
    ab = np.asarray(about, float)
    M = np.eye(3)
    M[:2, :2] = A
    M[:2, 2] = ab - A @ ab + np.asarray(t, float)
    return M


DIHEDRAL = {
    "identity": lambda w, h: np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1.0]]),
    "flip_x": lambda w, h: np.array([[-1, 0, w], [0, 1, 0], [0, 0, 1.0]]),
    "flip_y": lambda w, h: np.array([[1, 0, 0], [0, -1, h], [0, 0, 1.0]]),
    "rot180": lambda w, h: np.array([[-1, 0, w], [0, -1, h], [0, 0, 1.0]]),
    "transpose": lambda w, h: np.array([[0, 1, 0], [1, 0, 0], [0, 0, 1.0]]),
    "rot90": lambda w, h: np.array([[0, 1, 0], [-1, 0, w], [0, 0, 1.0]]),
    "rot270": lambda w, h: np.array([[0, -1, h], [1, 0, 0], [0, 0, 1.0]]),
    "anti_transpose": lambda w, h: np.array([[0, -1, h], [-1, 0, w], [0, 0, 1.0]]),
}
DIHEDRAL_IMG = {
    "identity": lambda a: a,
    "flip_x": lambda a: a[:, ::-1],
    "flip_y": lambda a: a[::-1, :],
    "rot180": lambda a: a[::-1, ::-1],
    "transpose": lambda a: a.swapaxes(0, 1),
    "rot90": lambda a: np.rot90(a, 1),
    "rot270": lambda a: np.rot90(a, 3),
    "anti_transpose": lambda a: a[::-1, ::-1].swapaxes(0, 1),
}


def check_dihedral():
    rng = np.random.default_rng(1)
    a = rng.random((37, 53))
    h, w = a.shape
    for name in DIHEDRAL:
        b = np.ascontiguousarray(DIHEDRAL_IMG[name](a))
        M = DIHEDRAL[name](w, h)
        for _ in range(30):
            x, y = int(rng.integers(0, w)), int(rng.integers(0, h))
            q = M @ np.array([x + 0.5, y + 0.5, 1.0])
            xi, yi = int(np.floor(q[0])), int(np.floor(q[1]))
            assert b[yi, xi] == a[y, x], name


def planted_set(extent_um):
    w, h = extent_um
    c = (w / 2.0, h / 2.0)
    d = 0.70710678
    return {
        "none": similarity(about=c),
        "flip": similarity(about=c, flip=True),
        "quarter_turn": similarity(deg=90, about=c),
        "rot7": similarity(deg=7, about=c),
        "scale1.02": similarity(scale=1.02, about=c),
        "offset50": similarity(t=(50 * d, 50 * d), about=c),
        "offset500": similarity(t=(500 * d, 500 * d), about=c),
        "flip_rot7_scale_offset500": similarity(scale=1.02, deg=7, t=(500 * d, 500 * d), about=c, flip=True),
    }


def to_index(Mc):
    Th = np.array([[1, 0, 0.5], [0, 1, 0.5], [0, 0, 1.0]])
    return np.linalg.inv(Th) @ Mc @ Th


def from_index(Mi):
    Th = np.array([[1, 0, 0.5], [0, 1, 0.5], [0, 0, 1.0]])
    return Th @ Mi @ np.linalg.inv(Th)


def warp_image(img, P_um, um_per_px, fill=0):
    h, w = img.shape[:2]
    S = np.diag([1.0 / um_per_px, 1.0 / um_per_px, 1.0])
    Mpx = to_index(S @ P_um @ np.linalg.inv(S))
    return cv2.warpAffine(img, Mpx[:2], (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=fill)


def frame_error(S_est_um, P_um, T_truth_um, extent_um):
    w, h = extent_um
    pts = np.array([[w / 2, h / 2], [0, 0], [w, 0], [0, h], [w, h]], float)
    est = apply(S_est_um, apply(P_um, pts))
    tru = apply(T_truth_um, pts)
    e = np.linalg.norm(est - tru, axis=1)
    return float(e[0]), float(e[1:].max()), float(e.max())


def tier_from(unseen):
    if not unseen:
        return "pending"
    p90 = unseen["p90_matched_8um"]
    if p90 is not None and p90 <= NUC_P90_UM and unseen["excess_8um"] >= EXCESS:
        return "aligned"
    if (unseen["median_nn_um"] <= WIDE_GATE_UM and unseen["excess_28um"] >= EXCESS) or (p90 is not None and p90 <= WIDE_GATE_UM and unseen["excess_8um"] >= EXCESS):
        return "approximate"
    return "pending"
