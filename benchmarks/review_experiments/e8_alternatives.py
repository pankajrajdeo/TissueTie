"""Q2: alternatives on the same synthetic windows: (a) mutual-nearest-neighbour matched distances inside a gate (median, p90),
(b) a signed median offset vector with a shifted-copy chance control (the approach of the histoalign QC module,
re-implemented here from its docstring; none of its code is run). Output: results/review_experiments/e8_alternatives.csv"""
import csv

from common import *
from scipy.spatial import cKDTree

rng = np.random.default_rng(20261214)
NW, REPS = 16, 30
rows = []
for dens in (500, 2000, 8000):
    for miss in (0.1, 0.5):
        for sig in (0.5, 1.0, 2.0):
            for s in (0, 1, 2, 3, 5, 10, 30):
                acc = {g: {"d": [], "n": 0, "n_pts": 0, "null_n": 0} for g in (4.0, 8.0)}
                vecs, null_counts, real_counts = [], [], []
                est_err = []
                for rep in range(REPS):
                    ang = rng.uniform(0, 2 * np.pi)
                    sh = s * np.array([np.cos(ang), np.sin(ang)])
                    allv, nreal, nnull, npts = [], 0, 0.0, 0
                    dd = {4.0: [], 8.0: []}
                    for w in range(NW):
                        he, pts, *_ = window_pair(rng, dens / 1e6, miss, miss, sig, sig, sh)
                        if len(he) < 5 or len(pts) < 5:
                            continue
                        npts += len(pts)
                        for g in (4.0, 8.0):
                            i, j = A._match(he, pts, g)
                            dd[g].append(np.linalg.norm(he[j] - pts[i], axis=1))
                            if g == 4.0:
                                allv.append(he[j] - pts[i])
                                nreal += len(i)
                                nn = np.mean([len(A._match(he, pts + k, g)[0]) for k in ((12, 12), (-12, 12), (12, -12), (-12, -12))])
                                nnull += nn
                    v = np.vstack(allv) if allv else np.zeros((0, 2))
                    med = np.median(v, axis=0) if len(v) else np.array([np.nan, np.nan])
                    est_err.append(np.hypot(*(med + sh)) if len(v) else np.nan)  # offset he - pts equals -shift
                    chance = nreal < 1.33 * nnull
                    real_counts.append(nreal / max(npts, 1))
                    null_counts.append(nnull / max(npts, 1))
                    for g in (4.0, 8.0):
                        acc[g]["d"].append(np.concatenate(dd[g]) if dd[g] else np.zeros(0))
                    vecs.append(chance)
                row = {"density_per_mm2": dens, "miss": miss, "sigma_each_side_um": sig, "true_shift_um": s,
                       "histoalign_style_median_offset_error_um": float(np.nanmedian(est_err)),
                       "histoalign_style_share_chance_censored": float(np.mean(vecs)),
                       "matched_share_gate4": float(np.mean(real_counts)), "null_share_gate4": float(np.mean(null_counts))}
                for g in (4.0, 8.0):
                    d = np.concatenate(acc[g]["d"]) if acc[g]["d"] else np.zeros(0)
                    row[f"gate{int(g)}_median_um"] = float(np.median(d)) if len(d) else None
                    row[f"gate{int(g)}_p90_um"] = float(np.percentile(d, 90)) if len(d) else None
                rows.append(row)
    print(dens, flush=True)
with open(RESULTS / "e8_alternatives.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
