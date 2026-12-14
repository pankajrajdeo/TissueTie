"""Q4: the image-keypoint residual on synthetic matches, using the package's own consensus, read and fit_candidates.
Layer = a Visium-like lattice (100 um pitch) in a disc; matches = reference-to-H&E keypoints. Output: results/review_experiments/e4_keypoints.json"""
import json

from common import *
from tissuetie import keypoints as kp
from tissuetie.propose import image_features as feat
from tissuetie.transforms import apply_transform

rng = np.random.default_rng(20261213)
R = 3250.0
C = np.array([3500.0, 3500.0])
T = np.array([800.0, 600.0])


def lattice():
    pts = []
    for r, y in enumerate(np.arange(0, 2 * R, 100 * np.sqrt(3) / 2)):
        for x in np.arange((r % 2) * 50.0, 2 * R, 100.0):
            pts.append((x + C[0] - R, y + C[1] - R))
    p = np.array(pts)
    return p[np.hypot(*(p - C).T) < R]


LAYER = lattice()


def matches_for(n=8000, noise=1.5, outliers=0.3, layer_shift=np.zeros(2), layer_scale=1.0, region=None, block=None):
    L = C + rng.uniform(-R, R, (n * 3, 2))
    L = L[np.hypot(*(L - C).T) < R][:n]
    if region is not None:
        L = L[region(L)]
    img = L + T + rng.normal(0, noise, L.shape)
    if block is not None:
        mask, d = block
        img[mask(L)] += d
    bad = rng.random(len(L)) < outliers
    img[bad] = L[bad] + T + rng.uniform(-800, 800, (bad.sum(), 2))
    lay = (L - 0) * layer_scale + layer_shift
    return feat.Matches(lay, img, "identity", 1.0, "as given", 2.0)


def evaluate(m, layer_pts=LAYER, true_err_fn=None):
    cands = feat.fit_candidates(m, 0)
    if not cands:
        return {"fit": False}
    anchor = max(cands, key=lambda c: (c.evidence["n_inliers"], -c.evidence["fit_residual_p90_um"]))
    cons = kp.consensus(m, anchor.transform)
    if cons is None:
        return {"fit": True, "consensus": False}
    r = kp.read(anchor.transform, m, cons, limit_um=28.0, layer_points=layer_pts)
    out = {k: r[k] for k in ("measured", "tier", "n_unseen", "n_windows", "coverage_share", "unseen_p90_um", "fit_p90_um")}
    out["n_matches"] = int(len(m.layer_um))
    out["n_unseen_candidates"] = int(cons.n_unseen_matches)
    if true_err_fn is not None:
        err = true_err_fn(anchor.transform, layer_pts)
        out["true_spot_error_p50_um"] = round(float(np.median(err)), 1)
        out["true_spot_error_p90_um"] = round(float(np.percentile(err, 90)), 1)
        out["true_share_spots_off_over_28um"] = round(float((err > 28).mean()), 3)
    return out


def err_vs_truth(rec, pts):
    return np.hypot(*(apply_transform(rec, pts) - (pts + T)).T)


out = {"correct": evaluate(matches_for(), true_err_fn=err_vs_truth)}
for d in (5, 20, 50, 70, 90, 150, 300, 600):
    out[f"reference origin wrong by {d} um (x and y)"] = evaluate(matches_for(layer_shift=np.array([d / np.sqrt(2)] * 2)), true_err_fn=err_vs_truth)
for k in (1.002, 1.01, 1.03, 1.1, 1.2):
    out[f"reference pixel size wrong by factor {k}"] = evaluate(matches_for(layer_scale=k), true_err_fn=err_vs_truth)
for f in (0.4, 0.5, 0.6, 0.7, 0.8):
    cut = C[0] - R + 2 * R * f
    out[f"reference is a crop covering the left {int(f*100)}% (x extent)"] = evaluate(matches_for(region=lambda L: L[:, 0] < cut), true_err_fn=err_vs_truth)
for share in (0.2, 0.3, 0.4, 0.5):
    cut = C[0] + R - 2 * R * share
    mask = lambda L, cut=cut: L[:, 0] >= cut
    out[f"right {int(share*100)}% of the tissue is a block displaced 150 um (torn or shifted piece), matches there follow it"] = \
        evaluate(matches_for(block=(mask, np.array([150.0, 0]))), true_err_fn=err_vs_truth) | {"true_share_spots_in_block": round(float(mask(LAYER).mean()), 3)}
json.dump(out, open(RESULTS / "e4_keypoints.json", "w"), indent=1)
for k, v in out.items():
    print(k, v)

# winner's curse: the keypoint path ranks candidates and reports the winner on the same unseen matches
rng2 = np.random.default_rng(1)
bias = []
for rep in range(300):
    n, K = 150, 5
    res = rng2.rayleigh(2.5, (K, n))
    pick = np.argmin(np.percentile(res, 90, axis=1))
    fresh = rng2.rayleigh(2.5, 100000)
    bias.append(np.percentile(res[pick], 90) - np.percentile(fresh, 90))
print("winners-curse bias (um) of the selected candidate's p90, 5 equal candidates, 150 unseen matches:", round(float(np.mean(bias)), 3))
json.dump({"winners_curse_bias_um": float(np.mean(bias)), "candidates": 5, "n_unseen": 150}, open(RESULTS / "e4_winners_curse.json", "w"))
