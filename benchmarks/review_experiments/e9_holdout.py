"""Q1: what the checkerboard does and does not protect. Uses the package's own _density, _shift (window shift search), the median
translation rule of refinements, and the nucleus statistic. Output: results/review_experiments/e9_holdout.json"""
import json

from common import *
from tissuetie.propose.nucleus_density import _density, _shift

rng = np.random.default_rng(20261215)
LAM = 2e-3
big = 160 + 2 * 80


def estimate_translation(true_shift, bias, sig=0.7, miss=0.2, n_fit=12):
    """Layer = truth moved by true_shift; the H&E detector has a systematic offset BIAS relative to the layer's detector.
    Returns the correction a median translation over fit windows would apply (image um)."""
    rows = []
    for _ in range(n_fit):
        t = points(rng, LAM, -80, 160 + 80)
        he = t[rng.random(len(t)) >= miss]
        he = he + rng.normal(0, sig, he.shape) + bias
        ly = t[rng.random(len(t)) >= miss]
        ly = ly + rng.normal(0, sig, ly.shape) + true_shift
        core = (ly >= 0).all(axis=1) & (ly < 160).all(axis=1)
        origin = np.array([-80.0, -80.0])
        da, db = _density(he - origin, big, 2.0), _density(ly[core] - origin, big, 2.0)
        dx, dy, z = _shift(da, db, 80)
        rows.append((dx, dy))
    return np.median(np.array(rows, float), axis=0)


out = {}
# 1. quantisation of the proposed translation (1 um grid)
errs = []
for _ in range(60):
    s = rng.uniform(-8, 8, 2)
    corr = estimate_translation(s, np.zeros(2))
    errs.append(np.hypot(*(s + corr)))
errs = np.array(errs)
out["translation_after_fit_residual_um"] = {"median": float(np.median(errs)), "p90": float(np.percentile(errs, 90)), "max": float(errs.max()),
                                            "note": "true shift random in +-8 um, 12 fit windows, 2000 nuclei/mm2, sigma 0.7, miss 20%"}
# 2. a detector bias shared by fit and held-out windows is absorbed and then reported as zero error
res = {}
for b in (0.0, 1.0, 2.0, 3.0):
    bias = np.array([b, 0.0])
    corr = estimate_translation(np.zeros(2), bias)
    recs = []
    for _ in range(100):
        t = points(rng, LAM, -MARGIN, WIN + MARGIN)
        he = t[rng.random(len(t)) >= 0.2]
        he = he + rng.normal(0, 0.7, he.shape) + bias
        ly = t[rng.random(len(t)) >= 0.2]
        ly = ly + rng.normal(0, 0.7, ly.shape) + corr
        core = (ly >= 0).all(axis=1) & (ly < 160).all(axis=1)
        if len(he) >= 5 and core.sum() >= 5:
            recs.append(record(he, ly[core]))
    d = decide(recs)
    res[f"detector_bias_{b}um"] = {"applied_correction_um": corr.tolist(), "p90_est_on_held_out_um": d["p90"], "tier": nucleus_tier(d),
                                    "true_registration_error_um": b, "note": "true layer-to-tissue shift is 0 in all rows"}
out["shared_detector_bias"] = res
json.dump(out, open(RESULTS / "e9_holdout.json", "w"), indent=1)
print(json.dumps(out, indent=1))
