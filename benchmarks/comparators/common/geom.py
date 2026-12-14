import numpy as np

CROP = 0.7


def to3(M):
    M = np.asarray(M, float)
    return M if M.shape == (3, 3) else np.vstack([M, [0, 0, 1]])


def apply(M, xy):
    M = to3(M)
    xy = np.asarray(xy, float)
    h = np.c_[xy, np.ones(len(xy))] @ M.T
    return h[:, :2] / h[:, 2:3]


def idx_to_um(w):
    sx, sy = (w, w) if np.isscalar(w) else (w[0], w[1])
    return np.array([[sx, 0, 0.5 * sx], [0, sy, 0.5 * sy], [0, 0, 1.0]])


def px_to_um(M_px, w_layer, w_image):
    return idx_to_um(w_image) @ to3(M_px) @ np.linalg.inv(idx_to_um(w_layer))


def um_to_px(M_um, w_layer, w_image):
    return np.linalg.inv(idx_to_um(w_image)) @ to3(M_um) @ idx_to_um(w_layer)


def similarity(scale=1.0, deg=0.0, t=(0.0, 0.0), about=(0.0, 0.0), flip=False):
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    R = np.array([[c, -s], [s, c]]) * scale
    F = np.diag([-1.0, 1.0]) if flip else np.eye(2)
    A = R @ F
    M = np.eye(3)
    M[:2, :2] = A
    M[:2, 2] = np.asarray(about) + np.asarray(t) - A @ np.asarray(about)
    return M


class Warp:
    def __init__(self, extent_um, grid=4, peak_um=25.0, seed=0):
        rng = np.random.default_rng(seed)
        self.ext = np.asarray(extent_um, float)
        self.gx = np.linspace(0, self.ext[0], grid)
        self.gy = np.linspace(0, self.ext[1], grid)
        d = rng.normal(size=(grid, grid, 2))
        d *= peak_um / np.abs(d).max()
        d[0, :] = d[-1, :] = 0
        d[:, 0] = d[:, -1] = 0
        self.d = d

    def disp(self, xy):
        from scipy.interpolate import RegularGridInterpolator
        out = np.zeros_like(xy)
        for k in range(2):
            f = RegularGridInterpolator((self.gy, self.gx), self.d[:, :, k], bounds_error=False, fill_value=0.0, method="cubic")
            out[:, k] = f(np.stack([np.clip(xy[:, 1], 0, self.ext[1]), np.clip(xy[:, 0], 0, self.ext[0])], 1))
        return out

    def forward(self, xy):
        xy = np.asarray(xy, float)
        return xy + self.disp(xy)

    def inverse(self, xy):
        xy = np.asarray(xy, float)
        x = xy.copy()
        for _ in range(30):
            x = xy - self.disp(x)
        return x


class Planted:
    def __init__(self, name, extent_um, seed=0):
        self.name = name
        w, h = extent_um
        c = (w / 2.0, h / 2.0)
        self.M = np.eye(3)
        self.warp = None
        self.crop = None
        n = name
        if n == "none":
            pass
        elif n == "flip":
            self.M = similarity(about=c, flip=True)
        elif n == "rot90":
            self.M = similarity(deg=90, about=c)
        elif n == "rot180":
            self.M = similarity(deg=180, about=c)
        elif n == "rot270":
            self.M = similarity(deg=270, about=c)
        elif n == "rot5":
            self.M = similarity(deg=5, about=c)
        elif n == "rot30":
            self.M = similarity(deg=30, about=c)
        elif n == "scale0.9":
            self.M = similarity(scale=0.9, about=c)
        elif n == "scale1.1":
            self.M = similarity(scale=1.1, about=c)
        elif n == "offset10pct":
            self.M = similarity(t=(0.1 * w, 0.0))
        elif n == "crop70":
            self.crop = (0.0, 0.0, CROP * w, CROP * h)
        elif n == "warp":
            self.warp = Warp(extent_um, 4, 25.0, seed)
        else:
            raise ValueError(n)

    def forward(self, xy):
        xy = np.asarray(xy, float)
        if self.warp is not None:
            return self.warp.forward(xy)
        return xy @ self.M[:2, :2].T + self.M[:2, 2]

    def inverse(self, xy):
        xy = np.asarray(xy, float)
        if self.warp is not None:
            return self.warp.inverse(xy)
        Mi = np.linalg.inv(self.M)
        return xy @ Mi[:2, :2].T + Mi[:2, 2]

    def keep(self, xy):
        if self.crop is None:
            return np.ones(len(xy), bool)
        x0, y0, x1, y1 = self.crop
        return (xy[:, 0] >= x0) & (xy[:, 0] < x1) & (xy[:, 1] >= y0) & (xy[:, 1] < y1)

    def out_size_px(self, shape_hw, w):
        h, wd = shape_hw
        if self.crop is None:
            return shape_hw
        return (int(self.crop[3] / w), int(self.crop[2] / w))

    def warp_image(self, img, w):
        import cv2
        h, wd = self.out_size_px(img.shape[:2], w)
        yy, xx = np.mgrid[0:h, 0:wd]
        out_um = np.stack([(xx.ravel() + 0.5) * w, (yy.ravel() + 0.5) * w], 1)
        src = self.inverse(out_um) if self.crop is None else out_um
        sx = (src[:, 0] / w - 0.5).reshape(h, wd).astype(np.float32)
        sy = (src[:, 1] / w - 0.5).reshape(h, wd).astype(np.float32)
        return cv2.remap(img, sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def he_canvas(P, extent_um):
    w, h = extent_um
    if P.warp is None and P.crop is None and P.name.startswith("rot"):
        c = P.forward(np.array([[0, 0], [w, 0], [0, h], [w, h]], float))
        lo, hi = c.min(0), c.max(0)
        return lo, hi - lo
    return np.zeros(2), (np.array([P.crop[2], P.crop[3]]) if P.crop is not None else np.array([w, h], float))


NAMES = ["none", "flip", "rot90", "rot180", "rot270", "rot5", "rot30", "scale0.9", "scale1.1", "offset10pct", "crop70", "warp"]


def umeyama(src, dst):
    src, dst = np.asarray(src, float), np.asarray(dst, float)
    ms, md = src.mean(0), dst.mean(0)
    a, b = src - ms, dst - md
    U, S, Vt = np.linalg.svd(b.T @ a / len(src))
    d = np.ones(2)
    if np.linalg.det(U) * np.linalg.det(Vt) < 0:
        d[-1] = -1
    R = U @ np.diag(d) @ Vt
    sc = (S * d).sum() / a.var(0).sum()
    M = np.eye(3)
    M[:2, :2] = sc * R
    M[:2, 2] = md - sc * R @ ms
    return M


COARSE_DEG = 4.0
COARSE_SHIFT = (0.04, -0.03)


def coarse_base(layer_um, image_um, canvas_extent_um):
    T = umeyama(layer_um, image_um)
    w, h = canvas_extent_um
    P = similarity(deg=COARSE_DEG, t=(COARSE_SHIFT[0] * w, COARSE_SHIFT[1] * h), about=(w / 2.0, h / 2.0))
    return P @ T, T


class Chain:
    def __init__(self, base, planted, canvas_um):
        self.base, self.planted, self.canvas_um = base, planted, canvas_um

    def forward(self, xy):
        xy = np.asarray(xy, float)
        if self.base is not None:
            xy = apply(self.base, xy)
        return self.planted.forward(xy)

    def inverse(self, xy):
        xy = self.planted.inverse(np.asarray(xy, float))
        if self.base is not None:
            xy = apply(np.linalg.inv(self.base), xy)
        return xy

    def keep(self, xy_in):
        xy = self.forward(xy_in)
        k = self.planted.keep(xy)
        W, H = self.canvas_um
        if self.planted.crop is not None:
            W, H = self.planted.crop[2], self.planted.crop[3]
        return k & (xy[:, 0] >= 0) & (xy[:, 0] < W) & (xy[:, 1] >= 0) & (xy[:, 1] < H)

    def out_shape(self, w_out):
        W, H = self.canvas_um
        if self.planted.crop is not None:
            W, H = self.planted.crop[2], self.planted.crop[3]
        return int(round(H / w_out)), int(round(W / w_out))

    def warp_image(self, img, w_src, w_out):
        import cv2
        h, wd = self.out_shape(w_out)
        yy, xx = np.mgrid[0:h, 0:wd]
        out_um = np.stack([(xx.ravel() + 0.5) * w_out, (yy.ravel() + 0.5) * w_out], 1)
        src = self.inverse(out_um)
        sx = (src[:, 0] / w_src[0] - 0.5).reshape(h, wd).astype(np.float32)
        sy = (src[:, 1] / w_src[1] - 0.5).reshape(h, wd).astype(np.float32)
        return cv2.remap(img, sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
