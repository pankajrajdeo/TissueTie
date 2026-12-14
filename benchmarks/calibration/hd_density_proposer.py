"""The density proposer alone on the Visium HD development pair: the 8 um bins of the array grid (start A frame) with their total counts as weights,
against the haematoxylin density of the H&E; the placement it proposes is compared with the vendor placement (a reference, not ground truth)."""
import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

import numpy as np


def bin_counts(h5_path: Path, barcodes: list) -> np.ndarray:
    import h5py

    with h5py.File(h5_path, "r") as f:
        m = f["matrix"]
        names = np.asarray(m["barcodes"][:]).astype(str)
        indptr = m["indptr"][:].astype(np.int64)
        total = np.zeros(len(names), np.float64)
        for a in range(0, len(names), 1_000_000):
            b = min(a + 1_000_000, len(names))
            data = m["data"][indptr[a]:indptr[b]].astype(np.float64)
            cum = np.concatenate([[0.0], np.cumsum(data)])
            total[a:b] = cum[indptr[a + 1:b + 1] - indptr[a]] - cum[indptr[a:b] - indptr[a]]
    by_name = dict(zip(names.tolist(), total.tolist()))
    return np.array([by_name.get(str(c), np.nan) for c in barcodes], float)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--threads", default="8")
    ap.add_argument("--unweighted", action="store_true")
    ap.add_argument("--at-vendor", action="store_true")
    a = ap.parse_args()
    import pandas as pd

    from tissuetie import threads
    from tissuetie.propose import density
    from tissuetie.pyramid import build_pyramid, open_pyramid
    from tissuetie.tissue import POROUS, find_tissue

    threads.configure(a.threads)
    hd = json.loads(Path(a.inputs).read_text())["hd"]
    mpp, bin_um = float(hd["microns_per_pixel"]), float(hd["bin_um"])
    src = Path(hd["binned"]) / "square_008um"
    pos = pd.read_parquet(src / "spatial" / "tissue_positions.parquet")
    pos = pos[pos["in_tissue"] == 1].reset_index(drop=True)
    layer = (pos[["array_col", "array_row"]].to_numpy(float) + 0.5) * bin_um
    vendor = pos[["pxl_col_in_fullres", "pxl_row_in_fullres"]].to_numpy(float) * mpp
    weights = None if a.unweighted else bin_counts(src / "filtered_feature_bc_matrix.h5", pos["barcode"].astype(str).tolist())
    Path(a.out).mkdir(parents=True, exist_ok=True)
    work = tempfile.TemporaryDirectory(dir=a.out)
    dest = Path(work.name) / "he.ome.tiff"
    try:
        pyr = open_pyramid(Path(hd["he_btf"]))
    except Exception:
        build_pyramid(Path(hd["he_btf"]), dest, um_per_px_declared=mpp)
        pyr = open_pyramid(dest)
    with pyr:
        tissue = find_tissue(pyr, POROUS)
        t0 = time.time()
        found, info = density.candidates(pyr, tissue, layer, {"matrix": np.eye(3).tolist()}, start_supplied=True, weights=weights)
        wall = time.time() - t0
    at = None
    if a.at_vendor:
        from scipy import fft, ndimage

        with open_pyramid(dest if dest.exists() else Path(hd["he_btf"])) as pyr2:
            tissue2 = find_tissue(pyr2, POROUS)
            he = density.he_map(pyr2, density.COARSE_UM)
            mask = density._tissue_at(tissue2, density.COARSE_UM, he.shape)
            c0 = vendor.mean(axis=0)
            p = vendor - c0
            reach = float(np.sqrt((p ** 2).sum(axis=1)).max()) * 1.1
            side = int(np.ceil(2 * reach / density.COARSE_UM)) + 4
            shape = (fft.next_fast_len(he.shape[0] + side), fft.next_fast_len(he.shape[1] + side))
            fixed = density._Fixed(ndimage.gaussian_filter(he, density.SMOOTH_PX), mask, shape)
            pose = {"frame": "start", "mirror": False, "deg": 0.0, "scale": 1.0, "lin": np.eye(2)}
            hit = density._coarse(fixed, p, [pose], density.COARSE_UM, np.zeros(2), weights)
            at = [{"ncc": round(float(h["ncc"]), 4), "centre_shift_um": [round(float(v), 1) for v in (h["centre_um"] - c0)]} for h in hit]
    rows = []
    for c in found:
        m = np.asarray(c.transform["matrix"], float)
        placed = (np.c_[layer, np.ones(len(layer))] @ m.T)[:, :2]
        gap = np.linalg.norm(placed - vendor, axis=1)
        rows.append({"name": c.name, "median_gap_um": round(float(np.median(gap)), 2), "p90_gap_um": round(float(np.percentile(gap, 90)), 2),
                     "evidence": c.evidence})
    summary = {"weighted": weights is not None, "wall_s": round(wall, 1), "info": info, "candidates": rows,
               "at_vendor_pose": at, "weights_total": None if weights is None else float(weights.sum())}
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps(summary, default=str)[:2000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
