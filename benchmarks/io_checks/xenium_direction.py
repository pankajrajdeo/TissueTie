import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd
import tifffile
from scipy import ndimage

ROOT = Path("<benchmark_archive>/sets")
OUT = Path("<work>/io_checks/out")
OUT.mkdir(parents=True, exist_ok=True)
TARGET_UM = 2.0
STAIN = np.array([[0.65, 0.70, 0.29], [0.07, 0.99, 0.11], [0.27, 0.57, 0.78]])
STAIN = STAIN / np.linalg.norm(STAIN, axis=1, keepdims=True)
UNMIX = np.linalg.inv(STAIN)


def ome_sizes(tif):
    out = {}
    if tif.is_ome and tif.ome_metadata:
        for el in ET.fromstring(tif.ome_metadata).iter():
            if el.tag.endswith("Pixels"):
                out = {k: el.get(k) for k in ("PhysicalSizeX", "PhysicalSizeY", "PhysicalSizeXUnit", "PhysicalSizeYUnit", "SizeX", "SizeY", "SizeC")}
                break
    return out


def tiff_resolution(tif):
    page = tif.pages.first
    xr, yr, ru = page.tags.get("XResolution"), page.tags.get("YResolution"), page.tags.get("ResolutionUnit")
    def one(t):
        if t is None:
            return None
        v = t.value
        return v[0] / v[1] if isinstance(v, tuple) else float(v)
    return {"XResolution": one(xr), "YResolution": one(yr), "ResolutionUnit": None if ru is None else str(ru.value)}


def haematoxylin(rgb):
    out = np.empty(rgb.shape[:2], np.float32)
    w = UNMIX[:, 0].astype(np.float32)
    for y in range(0, rgb.shape[0], 512):
        od = -np.log((rgb[y:y + 512].astype(np.float32) + 1.0) / 256.0)
        out[y:y + 512] = np.clip(od @ w, 0, None)
    return out


def load_level(path, target_um):
    with tifffile.TiffFile(path) as tif:
        sizes = ome_sizes(tif)
        res = tiff_resolution(tif)
        series = tif.series[0]
        levels = list(series.levels)
        um0 = float(sizes["PhysicalSizeX"])
        w0 = levels[0].shape[levels[0].axes.index("X")]
        pick = 0
        for i, lv in enumerate(levels):
            w = lv.shape[lv.axes.index("X")]
            if um0 * w0 / w <= target_um * 1.001:
                pick = i
        lv = levels[pick]
        arr = lv.asarray()
        axes = lv.axes
        info = {"axes": axes, "shape0": list(levels[0].shape), "n_levels": len(levels), "level": pick, "ome": sizes, "tiff": res,
                "level_shape": list(lv.shape), "dtype": str(arr.dtype)}
    if axes == "SYX":
        arr = np.moveaxis(arr, 0, -1)
    elif axes != "YXS":
        raise ValueError(f"axes {axes}")
    ratio = w0 / arr.shape[1]
    return arr, ratio, um0, info


def sample(h, px, py):
    return ndimage.map_coordinates(h, [py, px], order=1, mode="constant", cval=np.nan)


def apply(m, xy):
    return xy @ m[:2, :2].T + m[:2, 2]


def score(h, ratio, he_xy0, rng, um_level):
    px, py = he_xy0[:, 0] / ratio - 0.5, he_xy0[:, 1] / ratio - 0.5
    inb = (px >= 0) & (py >= 0) & (px <= h.shape[1] - 1) & (py <= h.shape[0] - 1)
    v = sample(h, px, py)
    mean = float(np.nanmean(v)) if inb.any() else float("nan")
    nulls = []
    for _ in range(12):
        ang = rng.uniform(0, 2 * np.pi)
        d = rng.uniform(100, 300) / um_level
        w = sample(h, px + d * np.cos(ang), py + d * np.sin(ang))
        nulls.append(np.nanmean(w))
    nulls = np.array(nulls)
    return {"in_bounds": float(inb.mean()), "mean_h": mean, "null_mean_h": float(nulls.mean()), "null_sd": float(nulls.std()),
            "z_vs_displaced": float((mean - nulls.mean()) / max(nulls.std(), 1e-9)), "ratio_vs_displaced": float(mean / max(nulls.mean(), 1e-9))}


def shift_scan(h, ratio, he_xy0, um_level, half_um=24, step_um=1.0):
    px, py = he_xy0[:, 0] / ratio - 0.5, he_xy0[:, 1] / ratio - 0.5
    ks = np.arange(-half_um, half_um + step_um, step_um)
    grid = np.zeros((len(ks), len(ks)))
    for i, dy in enumerate(ks):
        for j, dx in enumerate(ks):
            grid[i, j] = np.nanmean(sample(h, px + dx / um_level, py + dy / um_level))
    i, j = np.unravel_index(np.nanargmax(grid), grid.shape)
    return {"best_dx_he_um": float(ks[j]), "best_dy_he_um": float(ks[i]), "mean_h_at_zero": float(grid[len(ks) // 2, len(ks) // 2]),
            "mean_h_at_best": float(grid[i, j]), "mean_h_at_edge": float(np.nanmean(np.r_[grid[0], grid[-1], grid[:, 0], grid[:, -1]]))}


def picture(name, rgb, ratio, um0, readings, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, len(readings), figsize=(6 * len(readings), 6.2))
    step = max(1, int(np.ceil(max(rgb.shape[:2]) / 1400)))
    small = rgb[::step, ::step]
    for ax, (label, xy0) in zip(np.atleast_1d(axes), readings.items()):
        ax.imshow(small)
        k = np.random.default_rng(0).choice(len(xy0), min(4000, len(xy0)), replace=False)
        ax.scatter(xy0[k, 0] / ratio / step, xy0[k, 1] / ratio / step, s=0.6, c="magenta", alpha=0.6, linewidths=0)
        ax.set_xlim(0, small.shape[1])
        ax.set_ylim(small.shape[0], 0)
        ax.set_title(f"{name}: {label}", fontsize=9)
        ax.axis("off")
    fig.tight_layout()
    fig.savefig(path, dpi=80)
    plt.close(fig)


def crop_picture(name, rgb, ratio, xy0, path, half_um=75, um_level=1.0):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    px, py = xy0[:, 0] / ratio, xy0[:, 1] / ratio
    inside = (px > 0) & (py > 0) & (px < rgb.shape[1]) & (py < rgb.shape[0])
    if not inside.any():
        return
    step = max(int(300 / um_level), 1)
    hist, xe, ye = np.histogram2d(px[inside], py[inside], bins=[np.arange(0, rgb.shape[1] + step, step), np.arange(0, rgb.shape[0] + step, step)])
    i, j = np.unravel_index(np.argmax(hist), hist.shape)
    cx, cy = (xe[i] + xe[i + 1]) / 2, (ye[j] + ye[j + 1]) / 2
    half = half_um / um_level
    x0, x1, y0, y1 = int(max(cx - half, 0)), int(min(cx + half, rgb.shape[1])), int(max(cy - half, 0)), int(min(cy + half, rgb.shape[0]))
    sel = inside & (px >= x0) & (px < x1) & (py >= y0) & (py < y1)
    fig, ax = plt.subplots(figsize=(6, 6))
    ax.imshow(rgb[y0:y1, x0:x1], extent=(x0, x1, y1, y0))
    ax.scatter(px[sel], py[sel], s=40, facecolors="none", edgecolors="magenta", linewidths=0.8)
    ax.set_title(f"{name}: nuclei under the winning reading, {2 * half_um:.0f} um window", fontsize=9)
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(path, dpi=100)
    plt.close(fig)


def run(name, he_name, align_name, morph_names):
    d = ROOT / name
    rng = np.random.default_rng(0)
    m = np.loadtxt(d / align_name, delimiter=",")
    exp = json.loads((d / "experiment.xenium").read_text())
    xpx = float(exp["pixel_size"])
    cells = pd.read_parquet(d / "cells.parquet", columns=["x_centroid", "y_centroid"])
    xy_um = cells[["x_centroid", "y_centroid"]].to_numpy(float)
    xy_um = xy_um[rng.choice(len(xy_um), min(30000, len(xy_um)), replace=False)]
    xy_xpx = xy_um / xpx
    rgb, ratio, um0, info = load_level(d / he_name, TARGET_UM)
    um_level = um0 * ratio
    h = ndimage.gaussian_filter(haematoxylin(rgb), 1.0)
    inv = np.linalg.inv(m)
    readings = {"A: file maps H&E px to Xenium px (use its inverse for nuclei)": apply(inv, xy_xpx),
                "B: file maps Xenium px to H&E px (apply it to nuclei)": apply(m, xy_xpx)}
    res = {"set": name, "software": exp.get("analysis_sw_version"), "run": exp.get("run_name"), "xenium_pixel_size_um": xpx,
           "matrix": m.tolist(), "he_level": info, "he_um_per_px_level0": um0, "he_um_per_px_scored": um_level,
           "xenium_extent_um": [float(xy_um[:, 0].min()), float(xy_um[:, 0].max()), float(xy_um[:, 1].min()), float(xy_um[:, 1].max())],
           "he_extent_um": [rgb.shape[1] * um_level, rgb.shape[0] * um_level],
           "matrix_scale": float(np.sqrt(abs(np.linalg.det(m[:2, :2])))), "n_nuclei": int(len(xy_um)), "readings": {}}
    for key, xy0 in readings.items():
        res["readings"][key] = {**score(h, ratio, xy0, rng, um_level)}
    best = max(res["readings"], key=lambda k: res["readings"][k]["z_vs_displaced"])
    res["best_reading"] = best
    res["best_scan"] = shift_scan(h, ratio, readings[best], um_level)
    picture(name, rgb, ratio, um0, readings, OUT / f"{name}_direction.png")
    del rgb
    fine, fratio, _, _ = load_level(d / he_name, 0.8)
    crop_picture(name, fine, fratio, readings[best], OUT / f"{name}_winning_zoom.png", um_level=um0 * fratio)
    (OUT / f"{name}_direction.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: res[k] for k in ("set", "software", "matrix_scale", "he_um_per_px_level0", "best_reading")}, indent=0))
    for k, v in res["readings"].items():
        print("  ", k[:2], v)
    print("   scan", res["best_scan"], flush=True)


def run_keypoints(name, he_name, align_name):
    d = ROOT / name
    rng = np.random.default_rng(0)
    kp = pd.read_csv(d / align_name)
    fixed, other = kp[["fixedX", "fixedY"]].to_numpy(float), kp[["alignmentX", "alignmentY"]].to_numpy(float)

    def fit(src, dst):
        a = np.c_[src, np.ones(len(src))]
        coef, *_ = np.linalg.lstsq(a, dst, rcond=None)
        m = np.eye(3)
        m[:2, :] = coef.T
        return m, float(np.abs(a @ coef - dst).max())

    f2o, err_f2o = fit(fixed, other)
    o2f, err_o2f = fit(other, fixed)
    exp = json.loads((d / "experiment.xenium").read_text())
    xpx = float(exp["pixel_size"])
    cells = pd.read_parquet(d / "cells.parquet", columns=["x_centroid", "y_centroid"])
    xy_xpx = cells[["x_centroid", "y_centroid"]].to_numpy(float)
    xy_xpx = xy_xpx[rng.choice(len(xy_xpx), min(30000, len(xy_xpx)), replace=False)] / xpx
    rgb, ratio, um0, info = load_level(d / he_name, TARGET_UM)
    um_level = um0 * ratio
    h = ndimage.gaussian_filter(haematoxylin(rgb), 1.0)
    readings = {"A: columns fixedX,fixedY are Xenium px and alignmentX,alignmentY are H&E px": apply(f2o, xy_xpx),
                "B: columns alignmentX,alignmentY are Xenium px and fixedX,fixedY are H&E px": apply(o2f, xy_xpx)}
    res = {"set": name, "software": exp.get("analysis_sw_version"), "n_keypoints": int(len(kp)), "he_um_per_px_level0": um0,
           "fit_scale_fixed_to_alignment": float(np.sqrt(abs(np.linalg.det(f2o[:2, :2])))), "fit_max_err_px_fixed_to_alignment": err_f2o,
           "he_level": info, "readings": {}}
    for key, xy0 in readings.items():
        res["readings"][key] = score(h, ratio, xy0, rng, um_level)
    res["best_reading"] = max(res["readings"], key=lambda k: res["readings"][k]["z_vs_displaced"])
    res["best_scan"] = shift_scan(h, ratio, readings[res["best_reading"]], um_level)
    picture(name, rgb, ratio, um0, readings, OUT / f"{name}_direction.png")
    (OUT / f"{name}_direction.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: res[k] for k in ("set", "fit_scale_fixed_to_alignment", "best_reading")}), flush=True)
    for k, v in res["readings"].items():
        print("  ", k[:2], v)


if __name__ == "__main__":
    if sys.argv[1] == "keypoints":
        run_keypoints("crc_P1", "Xenium_V1_Human_Colon_Cancer_P1_CRC_Add_on_FFPE_he_image.ome.tif",
                      "Xenium_V1_Human_Colon_Cancer_P1_CRC_Add_on_FFPE_he_imagealignment.csv")
        sys.exit(0)
    jobs = {"breast_rep1": ("Xenium_FFPE_Human_Breast_Cancer_Rep1_he_image.ome.tif", "Xenium_FFPE_Human_Breast_Cancer_Rep1_he_imagealignment.csv"),
            "breast_rep2": None,
            "breast_5k": ("Xenium_Prime_Breast_Cancer_FFPE_he_image.ome.tif", "Xenium_Prime_Breast_Cancer_FFPE_he_imagealignment.csv"),
            "crc_io": ("Xenium_V1_Human_Colorectal_Cancer_Addon_FFPE_he_image.ome.tif", "Xenium_V1_Human_Colorectal_Cancer_Addon_FFPE_he_imagealignment.csv")}
    for name in sys.argv[1:]:
        he, al = jobs[name]
        run(name, he, al, None)
