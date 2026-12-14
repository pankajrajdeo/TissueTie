import argparse, json, time
import numpy as np
import cv2
import tifffile

ap = argparse.ArgumentParser()
ap.add_argument("--inputs"); ap.add_argument("--points"); ap.add_argument("--out"); ap.add_argument("--setting", default="default")
a = ap.parse_args()
inp = json.load(open(a.inputs))
cv2.setNumThreads(8)


def gray_u8(img, invert=False):
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    if img.dtype != np.uint8:
        lo, hi = np.percentile(img[::4, ::4], [1, 99.5])
        img = np.clip((img.astype(np.float32) - lo) / max(hi - lo, 1e-6), 0, 1)
        img = (img * 255).astype(np.uint8)
    return 255 - img if invert else img


mol = gray_u8(tifffile.imread(inp["mol"]))
he = gray_u8(tifffile.imread(inp["he"]), invert=inp.get("mol_kind", "dapi") != "brightfield")
sift = cv2.SIFT_create(nfeatures=50000) if a.setting == "cap50000" else cv2.SIFT_create()


def detect(img):
    if a.setting != "tiled":
        return sift.detectAndCompute(img, None)
    ts, ov = 4096, 256
    tile_sift = cv2.SIFT_create(nfeatures=4000)
    kps, des = [], []
    for y0 in range(0, img.shape[0], ts):
        for x0 in range(0, img.shape[1], ts):
            y1, x1 = min(y0 + ts + ov, img.shape[0]), min(x0 + ts + ov, img.shape[1])
            k, d = tile_sift.detectAndCompute(img[y0:y1, x0:x1], None)
            if d is None:
                continue
            for kk in k:
                kk.pt = (kk.pt[0] + x0, kk.pt[1] + y0)
            kps += list(k)
            des.append(d)
    return kps, np.concatenate(des)


k1, d1 = detect(mol)
k2, d2 = detect(he)
flann = cv2.FlannBasedMatcher(dict(algorithm=1, trees=5), dict(checks=50))
pairs = flann.knnMatch(d1, d2, k=2)
good = [m for m, n in (p for p in pairs if len(p) == 2) if m.distance < 0.75 * n.distance]
if len(good) < 3:
    raise SystemExit(f"only {len(good)} matches after the ratio test")
src = np.float32([k1[m.queryIdx].pt for m in good])
dst = np.float32([k2[m.trainIdx].pt for m in good])
M, inl = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=3.0)
if M is None:
    raise SystemExit("RANSAC found no transform")
M3 = np.vstack([M, [0, 0, 1]])
how = {"cap50000": "nfeatures=50000 (keypoint cap)", "tiled": "run per 4096 px tile (256 px overlap) with nfeatures=4000 per tile so that 1 um images fit 32 GB"}.get(a.setting, "defaults")
json.dump({"status": "ok", "matrix_px": M3.tolist(), "manual_steps": 0, "notes": f"SIFT {how}, FLANN ratio 0.75, RANSAC similarity 3 px; {int(inl.sum())} inliers of {len(good)} matches; he image inverted grey, mol image percentile-scaled grey", "inliers": int(inl.sum())}, open(a.out + "/raw.json", "w"))
