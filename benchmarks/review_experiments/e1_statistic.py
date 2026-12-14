"""Q2: the nucleus statistic on synthetic point patterns, using the package's own window_distances, null_step,
_nucleus_summary and thresholds. Fixed seed. Output: results/review_experiments/e1_statistic.csv"""
import csv
import sys
import time

from common import *

SEED = 20261210
DENS = [500, 1000, 2000, 4000, 8000]
MISS = [0.1, 0.3, 0.5]
SIG = [0.5, 1.0, 2.0]
SHIFTS = [0, 1, 2, 3, 5, 10, 30]
NWIN = 16
REPS = int(sys.argv[1]) if len(sys.argv) > 1 else 12


def one_cell(rng, dens, miss, sig, s):
    lam = dens / 1e6
    out = []
    for rep in range(REPS):
        ang = rng.uniform(0, 2 * np.pi)
        shift = s * np.array([np.cos(ang), np.sin(ang)])
        recs = section(rng, NWIN, lam, miss, miss, sig, sig, lambda w: shift)
        out.append(decide(recs))
    return out


rows = []
t0 = time.time()
rng = np.random.default_rng(SEED)
for dens in DENS:
    for miss in MISS:
        for sig in SIG:
            for s in SHIFTS:
                res = one_cell(rng, dens, miss, sig, s)
                tp50, tp90 = true_pair_stats(rng, dens / 1e6, miss, miss, sig, sig, np.array([s, 0.0]))
                tiers = [nucleus_tier(d) for d in res]
                meas = [d for d in res if d and d["measured"]]
                rows.append({"density_per_mm2": dens, "miss": miss, "sigma_each_side_um": sig, "true_shift_um": s,
                             "reps": REPS, "share_measured": len(meas) / REPS,
                             "share_nucleus_tier": tiers.count("nucleus") / REPS,
                             "share_censored_of_measured": (np.mean([d["censored"] for d in meas]) if meas else None),
                             "median_p90_est_um": (float(np.median([d["p90"] for d in meas])) if meas else None),
                             "p10_p90_est_um": (float(np.percentile([d["p90"] for d in meas], 10)) if meas else None),
                             "p90_p90_est_um": (float(np.percentile([d["p90"] for d in meas], 90)) if meas else None),
                             "median_p50_est_um": (float(np.median([d["p50"] for d in meas])) if meas else None),
                             "median_matched_share": (float(np.median([d["frac"] for d in meas])) if meas else None),
                             "true_pair_p50_um": tp50, "true_pair_p90_um": tp90})
    print(dens, round(time.time() - t0), "s", flush=True)
with open(RESULTS / "e1_statistic.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
