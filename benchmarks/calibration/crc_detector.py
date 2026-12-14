"""Two H&E nucleus detectors against the Xenium nucleus polygons' centroids on sampled windows of the development pair crc_P1,
under a similarity fitted to 10x's eight keypoints: detections per layer nucleus, the share of layer nuclei with a detection
within 3 um and the share of detections with a layer nucleus within 3 um. Only crc_P1 is used."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import ndimage, spatial

D = Path("<benchmark_archive>/sets/crc_P1")
PRE = "Xenium_V1_Human_Colon_Cancer_P1_CRC_Add_on_FFPE"
HE_UM, XE_UM = 0.2737768, 0.2125
UM = 0.5


def similarity(src, dst):
    ms, md = src.mean(0), dst.mean(0)
    a, b = src - ms, dst - md
    u, s, vt = np.linalg.svd(b.T @ a)
    d = np.sign(np.linalg.det(u @ vt))
    r = u @ np.diag([1, d]) @ vt
    m = np.eye(3)
    m[:2, :2] = (s * [1, d]).sum() / (a ** 2).sum() * r
    m[:2, 2] = md - m[:2, :2] @ ms
    return m


def percentile_peaks(img, sigma_um=1.2, separation_um=2.5, percentile=60.0):
    from tissuetie.stain import hed

    h = np.maximum(hed(img)[..., 0], 0)
    blur = ndimage.gaussian_filter(h, sigma_um / UM)
    size = 2 * int(round(separation_um / UM)) + 1
    peak = (blur == ndimage.maximum_filter(blur, size=size)) & (blur > np.percentile(blur, percentile)) & (img.max(axis=-1) > 12)
    y, x = np.nonzero(peak)
    return np.c_[x + 0.5, y + 0.5] * UM


def scores(found, layer, tol=3.0):
    if len(found) == 0 or len(layer) == 0:
        return 0.0, 0.0
    tf, tl = spatial.cKDTree(found), spatial.cKDTree(layer)
    return float((tf.query(layer)[0] <= tol).mean()), float((tl.query(found)[0] <= tol).mean())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--windows", type=int, default=80)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    from tissuetie import align
    from tissuetie.propose import nucleus_density as nd
    from tissuetie.pyramid import open_pyramid
    from tissuetie.tissue import POROUS, find_tissue
    from tissuetie.transforms import apply_transform

    lm = pd.read_csv(D / f"{PRE}_he_imagealignment.csv")
    m = similarity(lm[["fixedX", "fixedY"]].to_numpy(float) * XE_UM, lm[["alignmentX", "alignmentY"]].to_numpy(float) * HE_UM)
    nb = pd.read_parquet(D / "nucleus_boundaries.parquet")
    nimg = apply_transform({"matrix": m.tolist()}, nb.groupby("cell_id")[["vertex_x", "vertex_y"]].mean().to_numpy(float))
    pyr = open_pyramid(D / f"{PRE}_he_image.ome.tif")
    tissue = find_tissue(pyr, POROUS)
    windows = align.tissue_windows(tissue, nd.REPORT)
    have = {(int(p[0]), int(p[1])) for p in np.floor(nimg / nd.WINDOW_UM).astype(int)}
    rng = np.random.default_rng(0)
    cand = [w for w in windows if (int(round(w[0] / nd.WINDOW_UM)), int(round(w[1] / nd.WINDOW_UM))) in have]
    rows = []
    for i in sorted(rng.choice(len(cand), size=min(a.windows, len(cand)), replace=False)):
        x0, y0 = cand[i]
        ln = nimg[(nimg[:, 0] >= x0) & (nimg[:, 0] < x0 + nd.WINDOW_UM) & (nimg[:, 1] >= y0) & (nimg[:, 1] < y0 + nd.WINDOW_UM)]
        img = np.asarray(pyr.read_um(x0, y0, nd.WINDOW_UM, nd.WINDOW_UM, int(nd.WINDOW_UM / UM), int(nd.WINDOW_UM / UM))[..., :3], dtype=np.uint8)
        ours = nd.detect_nuclei(img, UM) * UM + [x0, y0]
        other = percentile_peaks(img) + [x0, y0]
        row = {"layer": len(ln), "ours": len(ours), "percentile": len(other)}
        row["ours_recall"], row["ours_precision"] = scores(ours, ln)
        row["pct_recall"], row["pct_precision"] = scores(other, ln)
        rows.append(row)
    f = pd.DataFrame(rows)
    f.to_csv(out / "detectors.csv", index=False)
    summary = {"windows": len(f), "layer_per_window_median": float(f.layer.median()),
               **{k: round(float(f[k].median()), 3) for k in ("ours", "percentile", "ours_recall", "ours_precision", "pct_recall", "pct_precision")},
               "ours_per_layer_nucleus": round(float((f.ours / f.layer).median()), 3), "percentile_per_layer_nucleus": round(float((f.percentile / f.layer).median()), 3)}
    (out / "detectors.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
