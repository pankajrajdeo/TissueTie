"""Q3: the displaced-copy null on periodic, clustered, dense and sparse patterns; and 3 um against 6 um.
Output: results/review_experiments/e2_null.json"""
import json

from common import *

rng = np.random.default_rng(20261211)
NW = 16


def lattice_truth(a, jitter):
    g = np.arange(-MARGIN - 3 * a, WIN + MARGIN + 3 * a, a)
    gx, gy = np.meshgrid(g, g)
    p = np.c_[gx.ravel(), gy.ravel()] + rng.normal(0, jitter, (gx.size, 2)) + rng.uniform(0, a, 2)
    return p[(p >= -MARGIN).all(axis=1) & (p < WIN + MARGIN).all(axis=1)]


def thomas_truth(lam, parents_per_mm2, sc):
    lo, hi = -MARGIN - 4 * sc, WIN + MARGIN + 4 * sc
    par = points(rng, parents_per_mm2 / 1e6, lo, hi)
    per = max(lam / (parents_per_mm2 / 1e6), 1)
    kids = np.vstack([p + rng.normal(0, sc, (rng.poisson(per), 2)) for p in par]) if len(par) else np.zeros((0, 2))
    return kids[(kids >= -MARGIN).all(axis=1) & (kids < WIN + MARGIN).all(axis=1)]


def run(truth_fn, shift, sig, miss, independent=False, nwin=NW, lam=0.0):
    recs = []
    for _ in range(nwin):
        t = truth_fn()
        he, pts, *_ = window_pair(rng, lam, miss, miss, sig, sig, shift, truth=t)
        if independent:
            t2 = truth_fn()
            _, pts, *_ = window_pair(rng, lam, miss, miss, sig, sig, np.zeros(2), truth=t2)
        if len(he) < 5 or len(pts) < 5:
            continue
        recs.append(record(he, pts))
    d = decide(recs)
    return d


def summarise(rs):
    meas = [r for r in rs if r and r["measured"]]
    return {"reps": len(rs), "share_measured": len(meas) / len(rs),
            "share_nucleus_tier": float(np.mean([nucleus_tier(r) == "nucleus" for r in rs])),
            "median_p90_est": float(np.median([r["p90"] for r in meas])) if meas else None,
            "median_matched_share": float(np.median([r["frac"] for r in meas])) if meas else None}


out = {}
REPS = 40
# (a) lattice: shift by a lattice vector looks perfectly aligned
for a in (8.0, 12.0):
    for jit in (0.5, 1.5, 3.0):
        for name, sv in (("0", np.zeros(2)), ("half_period_diag", np.array([a / 2, a / 2])), ("one_period_x", np.array([a, 0.0])),
                         ("one_period_diag", np.array([a, a])), ("2.4um", np.array([2.4, 0.0]))):
            lam = 1 / a ** 2
            rs = [run(lambda: lattice_truth(a, jit), sv, 0.7, 0.2, lam=lam) for _ in range(REPS)]
            out[f"lattice a={a} jitter={jit} shift={name}"] = {"true_shift_um": float(np.hypot(*sv)), **summarise(rs)}
# (b) independent clustered, dense: no correspondence at all
for lam_mm2, parents, sc in ((8000, 100, 15.0), (20000, 100, 15.0), (20000, 400, 10.0), (4000, 50, 25.0)):
    rs = [run(lambda: thomas_truth(lam_mm2 / 1e6, parents, sc), np.zeros(2), 0.7, 0.2, independent=True, lam=lam_mm2 / 1e6)
          for _ in range(100)]
    out[f"clustered independent density={lam_mm2} parents/mm2={parents} sigma_c={sc}"] = {**summarise(rs), "note": "no correspondence"}
# clustered, true correspondence, shifted 30 um (should be refused)
for lam_mm2, parents, sc in ((8000, 100, 15.0), (20000, 400, 10.0)):
    rs = [run(lambda: thomas_truth(lam_mm2 / 1e6, parents, sc), np.array([30.0, 0]), 0.7, 0.2, lam=lam_mm2 / 1e6) for _ in range(100)]
    out[f"clustered shifted30 density={lam_mm2} parents/mm2={parents} sigma_c={sc}"] = summarise(rs)
# (c) sparse tissue, correct alignment
for dens in (100, 200, 300, 500):
    for nwin in (16, 100):
        rs = [run(lambda lam=dens / 1e6: points(rng, lam, -MARGIN, WIN + MARGIN), np.zeros(2), 0.7, 0.2, nwin=nwin, lam=dens / 1e6)
              for _ in range(60)]
        out[f"sparse density={dens} windows={nwin} aligned(sigma 0.7/side, miss 20%)"] = summarise(rs)
# (d) 3 vs 6 um and neighbours, density 2000, miss 30%, sigma 1
for s in (0, 1, 1.5, 2, 3, 4, 6, 8):
    rs = [run(lambda: points(rng, 2e-3, -MARGIN, WIN + MARGIN), s * np.array([np.cos(a), np.sin(a)]), 1.0, 0.3, lam=2e-3)
          for a in rng.uniform(0, 2 * np.pi, 100)]
    out[f"separation density=2000 miss=0.3 sigma=1.0 shift={s}"] = {**summarise(rs),
        "p90_est_p10": float(np.percentile([r["p90"] for r in rs if r["measured"]], 10)),
        "p90_est_p90": float(np.percentile([r["p90"] for r in rs if r["measured"]], 90))}
json.dump(out, open(RESULTS / "e2_null.json", "w"), indent=1)
for k, v in out.items():
    print(k, {a: (round(b, 3) if isinstance(b, float) else b) for a, b in v.items()})
