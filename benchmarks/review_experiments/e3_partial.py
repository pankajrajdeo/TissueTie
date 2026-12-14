"""Q1/Q2: what the tier says when only part of a section is aligned (rotation or scale error, a displaced block).
Uses the package's _nucleus_summary on all windows of one checkerboard colour of a disc of tissue.
Output: results/review_experiments/e3_partial.csv"""
import csv

from common import *

rng = np.random.default_rng(20261212)
R = 3000.0
LAM, MISS, SIG = 2e-3, 0.2, 0.7
cx = np.arange(-R, R, WIN)
cy = np.arange(-R, R, WIN)
wins = [(x, y) for i, x in enumerate(cx) for j, y in enumerate(cy) if (i + j) % 2 == 1 and np.hypot(x + WIN / 2, y + WIN / 2) < R]
print(len(wins), "windows")


def shift_rot(deg):
    th = np.deg2rad(deg)
    return lambda x, y: th * np.array([-(y + WIN / 2), (x + WIN / 2)])


def shift_scale(frac):
    return lambda x, y: frac * np.array([x + WIN / 2, y + WIN / 2])


def shift_block(share, mag):
    xs = np.quantile([w[0] for w in wins], 1 - share)
    return lambda x, y: np.array([mag, 0.0]) if x >= xs else np.zeros(2)


cases = {}
for deg in (0, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0):
    cases[f"rotation {deg} deg about centre"] = shift_rot(deg)
for f in (0.0005, 0.001, 0.003, 0.01):
    cases[f"scale error {f}"] = shift_scale(f)
for share in (0.1, 0.3, 0.5, 0.7):
    for mag in (15.0, 40.0):
        cases[f"{int(share*100)}% of windows displaced {mag:g} um, rest exact"] = shift_block(share, mag)
rows = []
for name, fn in cases.items():
    res = []
    shifts = np.array([np.hypot(*fn(x, y)) for x, y in wins])
    for rep in range(3):
        recs = []
        for x, y in wins:
            he, pts, *_ = window_pair(rng, LAM, MISS, MISS, SIG, SIG, fn(x, y))
            if len(he) >= 5 and len(pts) >= 5:
                recs.append(record(he, pts))
        res.append(decide(recs))
    d = res[0]
    rows.append({"case": name, "share_windows_shift_le_3um": float((shifts <= 3).mean()), "share_le_10um": float((shifts <= 10).mean()),
                 "true_median_shift_um": float(np.median(shifts)), "true_p90_shift_um": float(np.percentile(shifts, 90)),
                 "max_shift_um": float(shifts.max()),
                 "tiers_3_reps": "/".join(nucleus_tier(r) for r in res), "measured": [bool(r["measured"]) for r in res].__str__(),
                 "p90_est_um": None if d["p90"] is None else round(d["p90"], 2), "matched_share": None if d["frac"] is None else round(d["frac"], 3),
                 "censored": d["censored"]})
    print(rows[-1], flush=True)
with open(RESULTS / "e3_partial.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
