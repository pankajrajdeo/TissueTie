"""Which pixel convention Space Ranger's tissue_hires_image uses relative to the full-resolution image: edge aligned (hires pixel i covers
full-resolution pixels [i / s, (i + 1) / s)) or index aligned (hires index = full-resolution index times the scale factor). Development
pair: Visium HD colorectal P1 (hd_Human_Colon_Cancer_P1). The full-resolution crop is area-reduced edge aligned to the hires grid and the
sub-pixel shift to the shipped hires image is measured by phase correlation on three tissue crops."""
import argparse
import json
import tarfile
from pathlib import Path

import cv2
import numpy as np
import tifffile
from PIL import Image

D = Path("<benchmark_archive>/sets/hd_Human_Colon_Cancer_P1")
PRE = "Visium_HD_Human_Colon_Cancer_P1"
CROP = 384


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with tarfile.open(D / f"{PRE}_spatial.tar.gz") as tar:
        names = tar.getnames()
        wanted = [n for n in names if n.endswith("tissue_hires_image.png")]
        tar.extractall(out, members=[tar.getmember(n) for n in wanted])
    hires_path = next(out.rglob("tissue_hires_image.png"))
    hires = np.asarray(Image.open(hires_path).convert("RGB"))
    h, w = hires.shape[:2]
    rows = []
    with tifffile.TiffFile(D / f"{PRE}_tissue_image.btf") as tif:
        level = tif.series[0].levels[0]
        store = level.aszarr()
        import zarr

        arr = zarr.open_array(store, mode="r")
        H0, W0 = arr.shape[:2]
        scale, scale_y = w / W0, h / H0
        grey = cv2.cvtColor(hires, cv2.COLOR_RGB2GRAY).astype(np.float32)
        cell = 8
        density = cv2.resize(255.0 - grey, (w // cell, h // cell), interpolation=cv2.INTER_AREA)
        order = np.argsort(-density, axis=None)
        picked = []
        for idx in order:
            cy, cx = np.unravel_index(idx, density.shape)
            y0, x0 = int(cy * cell - CROP // 2), int(cx * cell - CROP // 2)
            if y0 < 8 or x0 < 8 or y0 + CROP > h - 8 or x0 + CROP > w - 8:
                continue
            if all(abs(y0 - p[0]) > 3 * CROP or abs(x0 - p[1]) > 3 * CROP for p in picked):
                picked.append((y0, x0))
            if len(picked) == 3:
                break
        for y0, x0 in picked:
            fy0, fx0, fy1, fx1 = y0 / scale, x0 / scale, (y0 + CROP) / scale, (x0 + CROP) / scale
            iy0, ix0, iy1, ix1 = int(np.floor(fy0)), int(np.floor(fx0)), int(np.ceil(fy1)), int(np.ceil(fx1))
            region = np.asarray(arr[iy0:iy1, ix0:ix1])[..., :3]
            edge = np.asarray(Image.fromarray(region).resize((CROP, CROP), Image.Resampling.BOX,
                                                             box=(fx0 - ix0, fy0 - iy0, fx1 - ix0, fy1 - iy0)))
            ref = cv2.cvtColor(hires[y0:y0 + CROP, x0:x0 + CROP], cv2.COLOR_RGB2GRAY).astype(np.float32)
            test = cv2.cvtColor(edge, cv2.COLOR_RGB2GRAY).astype(np.float32)
            window = cv2.createHanningWindow((CROP, CROP), cv2.CV_32F)
            (dx, dy), response = cv2.phaseCorrelate(ref * 1.0, test * 1.0, window)
            rows.append({"crop_y0": y0, "crop_x0": x0, "shift_x_hires_px": round(float(dx), 4), "shift_y_hires_px": round(float(dy), 4),
                         "response": round(float(response), 4)})
    fit = {}
    for axis, key, pos in (("x", "shift_x_hires_px", "crop_x0"), ("y", "shift_y_hires_px", "crop_y0")):
        slope, intercept = np.polyfit([r[pos] for r in rows], [r[key] for r in rows], 1)
        fit[axis] = {"intercept_hires_px": round(float(intercept), 4), "slope_per_hires_px": round(float(slope), 7),
                     "median_hires_px": round(float(np.median([r[key] for r in rows])), 4)}
    result = {"hires_shape": [h, w], "fullres_shape": [int(H0), int(W0)], "scale_from_shapes": [scale, scale_y],
              "expected_if_index_aligned_hires_px": round(0.5 * (1 - scale), 4), "crops": rows, "linear_fit": fit}
    (out / "hires_convention.json").write_text(json.dumps(result, indent=1))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
