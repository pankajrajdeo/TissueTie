import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(Path(__file__).resolve().parent / "shims"), str(ROOT / "tests")]
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
RESULTS = ROOT / "results" / "review_experiments"
RESULTS.mkdir(parents=True, exist_ok=True)

import numpy as np

from tissuetie import align as A

WIN, MARGIN = 160.0, 40.0
GRID = np.linspace(0, A.DECONV_REACH_UM, 401)


def points(rng, lam_um2, lo, hi):
    n = rng.poisson(lam_um2 * (hi - lo) ** 2)
    return rng.uniform(lo, hi, (n, 2))


def window_pair(rng, lam, miss_he, miss_ly, sig_he, sig_ly, shift, truth=None, fp=0.0):
    """One window: the H&E nuclei (region of the window plus margin) and the layer's nuclei under a true shift.
    Returns (nuc, layer_points_in_core, pair_distances_of_true_pairs_in_core)."""
    lo, hi = -MARGIN, WIN + MARGIN
    t = points(rng, lam, lo, hi) if truth is None else truth
    kh = rng.random(len(t)) >= miss_he
    kl = rng.random(len(t)) >= miss_ly
    he = t[kh] + rng.normal(0, sig_he, (kh.sum(), 2))
    if fp:
        he = np.vstack([he, points(rng, fp * lam, lo, hi)])
    ly_full = t[kl] + rng.normal(0, sig_ly, (kl.sum(), 2)) + shift
    core = (ly_full >= 0).all(axis=1) & (ly_full < WIN).all(axis=1)
    both = kh & kl
    he_of_both = t[both] + 0
    pts = ly_full[core]
    return he, pts, t, kh, kl, core


def record(he, pts):
    step = A.null_step(he, MARGIN)
    r, n0 = A.window_distances(he, pts, step)
    return {"n": len(r), "n_null": len(n0), "real": np.searchsorted(np.sort(r), GRID, side="right"),
            "null": np.searchsorted(np.sort(n0), GRID, side="right")}


def section(rng, nwin, lam, miss_he, miss_ly, sig_he, sig_ly, shift_fn, fp=0.0):
    recs, pair_d = [], []
    for w in range(nwin):
        shift = shift_fn(w)
        he, pts, t, kh, kl, core = window_pair(rng, lam, miss_he, miss_ly, sig_he, sig_ly, shift, fp=fp)
        if len(he) < 5 or len(pts) < 5:
            continue
        recs.append(record(he, pts))
    return recs


def true_pair_stats(rng, lam, miss_he, miss_ly, sig_he, sig_ly, shift, n=4000):
    """The distance between the two detections of the same nucleus (both detected): its median and 90th percentile."""
    kh = np.ones(n, bool)
    d = np.hypot(*(rng.normal(0, sig_he, (n, 2)) - rng.normal(0, sig_ly, (n, 2)) - shift).T)
    return float(np.median(d)), float(np.percentile(d, 90))


def decide(recs):
    if not recs:
        return None
    sm = A._nucleus_summary(recs)
    if "excess" not in sm:
        return {"measured": False, "p90": None, "p50": None, "frac": None, "censored": None, "excess": None, "n": sm["n_points"]}
    p90 = None if sm["p50"] is None else sm["p50"] * A.RAYLEIGH_P90_OVER_P50
    return {"measured": sm["measured"], "p90": p90, "p50": sm["p50"], "frac": sm["frac"], "censored": sm["censored"],
            "excess": sm["excess"], "n": sm["n_points"], "bar": sm["bar"]}


def nucleus_tier(d, nuc_limit=3.0, tissue_limit=28.0):
    if d is None or not d["measured"]:
        return "unmeasured"
    if not d["censored"] and d["p90"] <= nuc_limit:
        return "nucleus"
    return "tissue" if d["p90"] <= tissue_limit else "pending"
