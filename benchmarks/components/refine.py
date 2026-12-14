import glob, os, sys
import numpy as np
import cv2
from scipy import ndimage as ndi
from scipy.interpolate import RBFInterpolator
from scipy.spatial import cKDTree

import common as C
import sections as S
import windows as Wn
import nucstats as N


class Sample:
    def __init__(self, ds, s):
        self.ds, self.s = ds, s
        self.wd = S.workdir(ds, s)
        self.win = Wn.select(ds, s)
        self.base = self.win["base_um_per_px"]
        self.T0 = np.diag([self.base, self.base, 1.0]) @ Wn.adopted_matrix(ds, s)
        self.nuc = np.load(self.wd + "/nuclei_um.npy").astype(np.float64)
        self.regions = [(w["x0"] * self.base, w["y0"] * self.base, (w["x0"] + w["size_px"]) * self.base, (w["y0"] + w["size_px"]) * self.base) for w in self.win["windows"]]
        self.parity = np.array([w["parity"] for w in self.win["windows"]])
        self._det = {}
        self._h = {}
        self.slide = None

    def det(self, name):
        if name not in self._det:
            z = np.load("%s/det/%s.npz" % (self.wd, name))
            self._det[name] = [z["xy_um"][z["win"] == k] for k in range(len(self.regions))]
        return self._det[name]

    def hwin(self, k):
        if k not in self._h:
            if self.slide is None:
                self.slide = C.open_slide(self.ds, self.s)
            w = self.win["windows"][k]
            rgb = C.read_window(self.slide, w["x0"], w["y0"], w["size_px"], w["size_px"])
            h = cv2.GaussianBlur(C.hematoxylin(rgb), (0, 0), 1.5 / self.base)
            self._h[k] = h
        return self._h[k]

    def X(self, T):
        return C.apply(T, self.nuc)

    def stats(self, T, detname, ks):
        X = self.X(T)
        D = self.det(detname)
        return [N.window_stats(X, D[k], self.regions[k]) for k in ks]


def pairs_in(X, D, region, gate):
    Xi = X[N.inside(X, region)]
    Di = D[N.inside(D, region)]
    i, j, d = N.mutual_pairs(Xi, Di, gate)
    return Xi[i], Di[j]


def detector_translation(sample, detname, ks, T, gates=(30.0, 12.0, 8.0)):
    t = np.zeros(2)
    X = sample.X(T)
    D = sample.det(detname)
    for g in gates:
        vec = []
        for k in ks:
            xa, da = pairs_in(X + t, D[k], sample.regions[k], g)
            if len(xa):
                vec.append(da - xa)
        if not vec:
            return t
        t = t + np.median(np.vstack(vec), axis=0)
    return t


def profile_translation(sample, ks, T, radius=12.0, step=0.5):
    X = sample.X(T)
    sh = np.arange(-radius, radius + 1e-9, step)
    acc = np.zeros((len(sh), len(sh)))
    n = 0
    for k in ks:
        r = sample.regions[k]
        Xi = X[N.inside(X, (r[0] + radius + 10, r[1] + radius + 10, r[2] - radius - 10, r[3] - radius - 10))]
        if len(Xi) < 100:
            continue
        h = sample.hwin(k)
        h = (h - h.mean()) / (h.std() + 1e-9)
        px = (Xi - np.array([r[0], r[1]])) / sample.base - 0.5
        for iy, dy in enumerate(sh):
            for ix, dx in enumerate(sh):
                c = np.stack([px[:, 1] + dy / sample.base, px[:, 0] + dx / sample.base])
                acc[iy, ix] += ndi.map_coordinates(h, c, order=1, mode="nearest").mean()
        n += 1
    if n == 0:
        return np.zeros(2)
    iy, ix = np.unravel_index(np.argmax(acc), acc.shape)

    def sub(a, b, c):
        d = a - 2 * b + c
        return 0.5 * (a - c) / d if abs(d) > 1e-12 else 0.0
    fx = sub(acc[iy, ix - 1], acc[iy, ix], acc[iy, ix + 1]) if 0 < ix < len(sh) - 1 else 0.0
    fy = sub(acc[iy - 1, ix], acc[iy, ix], acc[iy + 1, ix]) if 0 < iy < len(sh) - 1 else 0.0
    return np.array([sh[ix] + fx * step, sh[iy] + fy * step])


def fit_affine_pairs(sample, detname, ks, T, gate=6.0):
    X = sample.X(T)
    D = sample.det(detname)
    xa, da = [], []
    for k in ks:
        a, b = pairs_in(X, D[k], sample.regions[k], gate)
        if len(a):
            xa.append(a)
            da.append(b)
    if not xa:
        return np.eye(3)
    xa, da = np.vstack(xa), np.vstack(da)
    M, inl = cv2.estimateAffine2D(xa.astype(np.float32), da.astype(np.float32), method=cv2.RANSAC, ransacReprojThreshold=3.0, maxIters=5000, confidence=0.999, refineIters=20)
    if M is None:
        return np.eye(3)
    return C.to3(M)


def fit_warp_pairs(sample, detname, ks, T, gate=6.0, cell=200.0, min_n=30, max_off=15.0):
    X = sample.X(T)
    D = sample.det(detname)
    pos, off = [], []
    for k in ks:
        a, b = pairs_in(X, D[k], sample.regions[k], gate)
        if not len(a):
            continue
        cl = np.floor(a / cell).astype(int)
        keys, inv = np.unique(cl, axis=0, return_inverse=True)
        inv = inv.ravel()
        for q in range(len(keys)):
            sel = inv == q
            if sel.sum() >= min_n:
                pos.append(a[sel].mean(0))
                off.append(np.median(b[sel] - a[sel], axis=0))
    if len(pos) < 6:
        return None
    pos, off = np.array(pos), np.array(off)
    return RBFInterpolator(pos, off, kernel="thin_plate_spline", smoothing=len(pos) * 1.0)


def apply_T_to_frame(T, t=None, A=None, warp=None, sample=None):
    X = C.apply(T, sample.nuc)
    if t is not None:
        X = X + t
    if A is not None:
        X = C.apply(A, X)
    if warp is not None:
        X = X + np.clip(warp(X), -15.0, 15.0)
    return X


def ladder(sample, detname, start_shift=(0.0, 0.0), do_profile=True):
    out = {"start": [], "translation_det": [], "translation_profile": [], "affine": [], "warp": []}
    T = sample.T0.copy()
    T[:2, 2] += np.asarray(start_shift)
    for fold in (0, 1):
        fit = [k for k in range(len(sample.regions)) if sample.parity[k] == fold]
        ev = [k for k in range(len(sample.regions)) if sample.parity[k] != fold]
        D = sample.det(detname)

        def stats_of(X):
            return [N.window_stats(X, D[k], sample.regions[k]) for k in ev]
        X0 = sample.X(T)
        out["start"] += stats_of(X0)
        radius = max(12.0, float(np.hypot(*start_shift)) + 12.0) if start_shift != (0.0, 0.0) else 12.0
        gates = (max(30.0, radius + 20), 12.0, 8.0)
        td = detector_translation(sample, detname, fit, T, gates)
        out["translation_det"] += stats_of(X0 + td)
        if do_profile:
            tp = profile_translation(sample, fit, T, radius=min(radius, 40.0), step=0.5 if radius <= 14 else 1.0)
            out["translation_profile"] += stats_of(X0 + tp)
            base_t = tp
        else:
            base_t = td
        T2 = T.copy()
        T2[:2, 2] += base_t
        A = fit_affine_pairs(sample, detname, fit, T2)
        X2 = sample.X(T2)
        out["affine"] += stats_of(C.apply(A, X2))
        Tw = np.array(A) @ T2
        warp = fit_warp_pairs(sample, detname, fit, Tw)
        Xw = sample.X(Tw)
        out["warp"] += stats_of(Xw + (np.clip(warp(Xw), -15.0, 15.0) if warp is not None else 0.0))
    return out
