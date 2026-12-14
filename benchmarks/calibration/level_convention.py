"""How a vendor-written pyramid relates its levels to level 0: by the whole-number reduction r that matches the level size to
within one level pixel, or by the ratio of the sizes rx = W0 / Wk and ry = H0 / Hk. For k in the given levels, a 512 px crop
of level k near the far corner and near the origin is compared by sub-pixel phase correlation with the matching region of
level 0 reduced by each rule; the residual shift is in level-k pixels (shifts of the far crop that differ from those of the near
crop are scale errors, a common shift is the constant offset of the way the levels were made)."""
import argparse
import json
import math

import cv2
import numpy as np
import tifffile
import zarr
from PIL import Image

CROP = 512


def whole_reduction(w0, h0, wk, hk):
    r = round(w0 / wk)
    return r if r >= 1 and abs(w0 - r * wk) < r and abs(h0 - r * hk) < r else None


def level_crop(level, x0, y0):
    return np.asarray(level[y0:y0 + CROP, x0:x0 + CROP])[..., :3]


def reduced(base, x0, y0, sx, sy):
    fx0, fy0 = x0 * sx, y0 * sy
    ix, iy = math.floor(fx0), math.floor(fy0)
    nx, ny = math.ceil(CROP * sx) + 2, math.ceil(CROP * sy) + 2
    region = np.asarray(base[iy:iy + ny, ix:ix + nx])[..., :3]
    box = (fx0 - ix, fy0 - iy, fx0 - ix + CROP * sx, fy0 - iy + CROP * sy)
    return np.asarray(Image.fromarray(np.ascontiguousarray(region)).resize((CROP, CROP), Image.Resampling.BOX, box=box))


def shift(a, b):
    ga = cv2.cvtColor(np.ascontiguousarray(a), cv2.COLOR_RGB2GRAY).astype(np.float32)
    gb = cv2.cvtColor(np.ascontiguousarray(b), cv2.COLOR_RGB2GRAY).astype(np.float32)
    (dx, dy), response = cv2.phaseCorrelate(ga, gb, cv2.createHanningWindow((CROP, CROP), cv2.CV_32F))
    return round(float(dx), 3), round(float(dy), 3), round(float(response), 3)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--levels", nargs="+", type=int, default=[3, 4, 5])
    a = ap.parse_args()
    out = []
    with tifffile.TiffFile(a.image) as tif:
        series = tif.series[0]
        levels = [zarr.open_array(series.aszarr(level=i), mode="r") for i in range(len(series.levels))]
        h0, w0 = levels[0].shape[:2]
        top = len(levels) - 1
        thumb = np.asarray(levels[top][:])[..., :3]
        tissue = cv2.cvtColor(thumb, cv2.COLOR_RGB2GRAY) < 215
        for k in a.levels:
            hk, wk = levels[k].shape[:2]
            r = whole_reduction(w0, h0, wk, hk)
            rx, ry = w0 / wk, h0 / hk
            per_thumb = (CROP * (rx if r is None else r)) / (w0 / thumb.shape[1])
            n = max(1, int(per_thumb))
            spots = []
            for gy in range(0, thumb.shape[0] - n, max(1, n // 2)):
                for gx in range(0, thumb.shape[1] - n, max(1, n // 2)):
                    if tissue[gy:gy + n, gx:gx + n].mean() >= 0.9:
                        spots.append((gx, gy))
            if not spots:
                continue
            for name, pick in (("near", min(spots, key=lambda p: p[0] + p[1])), ("far", max(spots, key=lambda p: p[0] + p[1]))):
                x0 = int(min(pick[0] * w0 / thumb.shape[1] / (rx if r is None else r), wk - CROP))
                y0 = int(min(pick[1] * h0 / thumb.shape[0] / (ry if r is None else r), hk - CROP))
                crop = level_crop(levels[k], x0, y0)
                row = {"level": k, "where": name, "x0": x0, "y0": y0, "shape_k": [wk, hk], "r": r, "rx": round(rx, 5), "ry": round(ry, 5)}
                if r is not None:
                    row["whole_r"] = shift(crop, reduced(levels[0], x0, y0, r, r))
                row["ratio_rx_ry"] = shift(crop, reduced(levels[0], x0, y0, rx, ry))
                out.append(row)
                print(json.dumps(row), flush=True)
    print("TABLE")
    print(json.dumps(out))


if __name__ == "__main__":
    main()
