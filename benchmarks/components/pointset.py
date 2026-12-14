import numpy as np
import cv2

import common as C
import matchers as MT


def raster(P, extent_um, res_um, sigma_um):
    w, h = int(np.ceil(extent_um[0] / res_um)), int(np.ceil(extent_um[1] / res_um))
    ix = np.floor(P[:, 0] / res_um).astype(int)
    iy = np.floor(P[:, 1] / res_um).astype(int)
    ok = (ix >= 0) & (ix < w) & (iy >= 0) & (iy < h)
    r = np.zeros((h, w), np.float32)
    np.add.at(r, (iy[ok], ix[ok]), 1.0)
    return cv2.GaussianBlur(r, (0, 0), sigma_um / res_um)


def to_u8(r):
    hi = np.percentile(r[r > 0], 99.5) if (r > 0).any() else 1.0
    return (255 * np.clip(r / (hi + 1e-9), 0, 1)).astype(np.uint8)


def coarse(A, D, ext_a, ext_b, res=8.0, sigma=16.0):
    ra, rb = to_u8(raster(A, ext_a, res, sigma)), to_u8(raster(D, ext_b, res, sigma))
    M, score, amb = MT.fft_orient(ra, rb, res)
    return M, score, amb


def tile_offsets(A, D, ext_b, tile_um, search_um, res, sigma, min_pts=150, min_ncc=0.2):
    Dr = raster(D, ext_b, res, sigma)
    pad = int(round(search_um / res))
    Dp = cv2.copyMakeBorder(Dr, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
    t = int(round(tile_um / res))
    ar = raster(A, ext_b, res, sigma)
    cen, off, sc = [], [], []
    H, W = Dr.shape
    for y in range(0, H - t + 1, t):
        for x in range(0, W - t + 1, t):
            x0, y0, x1, y1 = x * res, y * res, (x + t) * res, (y + t) * res
            n = ((A[:, 0] >= x0) & (A[:, 0] < x1) & (A[:, 1] >= y0) & (A[:, 1] < y1)).sum()
            if n < min_pts:
                continue
            tpl = ar[y:y + t, x:x + t]
            reg = Dp[y:y + t + 2 * pad, x:x + t + 2 * pad]
            if tpl.std() < 1e-6 or reg.std() < 1e-6:
                continue
            r = cv2.matchTemplate(reg, tpl, cv2.TM_CCOEFF_NORMED)
            _, mx, _, loc = cv2.minMaxLoc(r)
            if mx < min_ncc:
                continue
            lx, ly = loc
            fx = fy = 0.0
            if 0 < lx < r.shape[1] - 1:
                a, b, c = r[ly, lx - 1], r[ly, lx], r[ly, lx + 1]
                d = a - 2 * b + c
                fx = 0.5 * (a - c) / d if abs(d) > 1e-12 else 0.0
            if 0 < ly < r.shape[0] - 1:
                a, b, c = r[ly - 1, lx], r[ly, lx], r[ly + 1, lx]
                d = a - 2 * b + c
                fy = 0.5 * (a - c) / d if abs(d) > 1e-12 else 0.0
            cen.append([(x + t / 2.0) * res, (y + t / 2.0) * res])
            off.append([(lx + fx - pad) * res, (ly + fy - pad) * res])
            sc.append(mx)
    return np.array(cen).reshape(-1, 2), np.array(off).reshape(-1, 2), np.array(sc)


def robust_affine(cen, off, thr_um, kind="affine"):
    if len(cen) < 6:
        return None, 0
    src = cen.astype(np.float32)
    dst = (cen + off).astype(np.float32)
    f = cv2.estimateAffine2D if kind == "affine" else cv2.estimateAffinePartial2D
    M, inl = f(src, dst, method=cv2.RANSAC, ransacReprojThreshold=thr_um, maxIters=5000, confidence=0.999)
    if M is None:
        return None, 0
    return C.to3(M), int(inl.sum())


def register(A, D, ext_a, ext_b):
    M0, score, amb = coarse(A, D, ext_a, ext_b)
    cur = M0
    info = {"coarse_score": score, "ambiguity": amb, "tiles": []}
    schedule = [(500.0, 200.0, 8.0, 12.0, 24.0, "similarity"), (400.0, 60.0, 2.0, 4.0, 8.0, "affine"), (300.0, 20.0, 1.0, 2.5, 5.0, "affine")]
    for tile, search, res, sigma, thr, kind in schedule:
        Ab = C.apply(cur, A)
        cen, off, sc = tile_offsets(Ab, D, ext_b, tile, search, res, sigma)
        M, n = robust_affine(cen, off, thr, kind)
        info["tiles"].append((len(cen), n))
        if M is None or n < 6:
            break
        cur = M @ cur
    return cur, info
