"""Calibration of the image-keypoint route (spot, bin and serial-section layers) on a simulated spot layer: a hexagonal
lattice of spots at 100 um pitch inside a 3.25 mm disc, image matches with centroid noise and 30 percent wrong matches,
the layer's frame correct, shifted by 30, 60 or 150 um, with a 20 percent block displaced by 15 or 150 um, or with the
reference covering only 70 or 80 percent of the layer. Every number comes from the package's own `keypoints.read`.
Output: results/measurement_calibration/keypoints.csv.
Run: env -u PYTHONPATH python benchmarks/calibration/keypoints.py [--reps N]"""
import argparse
import csv
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src")]

from tissuetie import keypoints as kp  # noqa: E402
from tissuetie.propose import image_features as feat  # noqa: E402

R, C, T = 3250.0, np.array([3500.0, 3500.0]), np.array([800.0, 600.0])
SEED = 20261211


def lattice(pitch=100.0):
    pts = []
    for r, y in enumerate(np.arange(0, 2 * R, pitch * np.sqrt(3) / 2)):
        for x in np.arange((r % 2) * pitch / 2, 2 * R, pitch):
            pts.append((x + C[0] - R, y + C[1] - R))
    p = np.array(pts)
    return p[np.hypot(*(p - C).T) < R]


def matches(rng, n=16000, shift=(0.0, 0.0), keep=None, block=None):
    L = C + rng.uniform(-R, R, (n * 3, 2))
    L = L[np.hypot(*(L - C).T) < R][:n]
    if keep is not None:
        L = L[keep(L)]
    img = L + T + rng.normal(0, 1.5, L.shape)
    if block is not None:
        mask, d = block
        img[mask(L)] += d
    bad = rng.random(len(L)) < 0.3
    img[bad] = L[bad] + T + rng.uniform(-800, 800, (int(bad.sum()), 2))
    return feat.Matches(L + np.asarray(shift), img, "identity", 1.0, "as given", 2.0)


def read(m, layer):
    cands = feat.fit_candidates(m, 0)
    anchor = max(cands, key=lambda c: (c.evidence["n_inliers"], -c.evidence["fit_residual_p90_um"]))
    cons = kp.consensus(m, anchor.transform)
    return kp.read(anchor.transform, m, cons, limit_um=28.0, layer_points=layer)


def scenario(name, rng):
    layer = lattice()
    side = np.sqrt(0.2) * 2 * R
    if name == "correct":
        return read(matches(rng), layer)
    if name.startswith("shift"):
        d = float(name[5:])
        return read(matches(rng, shift=(d / np.sqrt(2),) * 2), layer)
    if name.startswith("block"):
        d = float(name[5:])
        c = C + rng.uniform(-R * 0.6, R * 0.6, 2)
        return read(matches(rng, block=(lambda L, c=c: (np.abs(L - c) <= side / 2).all(axis=1), np.array([d, 0.0]))), layer)
    cut = C[0] - R + 2 * R * float(name[4:])
    return read(matches(rng, keep=lambda L: L[:, 0] < cut), layer)


SCENARIOS = ("correct", "shift30", "shift40", "shift55", "shift60", "shift150", "block15", "block150", "crop0.8", "crop0.7")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=20)
    ap.add_argument("--factor", type=float, default=None)
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    if a.factor is not None:
        kp.FOOTPRINT_PITCH_FACTOR = a.factor
    rows = []
    for i, name in enumerate(SCENARIOS):
        if a.only and name not in a.only:
            continue
        got = [scenario(name, np.random.default_rng([SEED, i, k])) for k in range(a.reps)]
        cov = np.array([g["covered_share"] if g["covered_share"] is not None else np.nan for g in got], float)
        pas = np.array([g["passed_share"] if g["passed_share"] is not None else np.nan for g in got], float)
        tiers = np.array([g["tier"] for g in got])
        fp = np.array([(g["footprint"] or {}).get("p90_um") or np.nan for g in got], float)
        lim = np.array([(g["footprint"] or {}).get("limit_um") or np.nan for g in got], float)
        rows.append({"scenario": name, "reps": a.reps, "covered_median": float(np.nanmedian(cov)),
                     "covered_p05": float(np.nanpercentile(cov, 5)), "covered_p95": float(np.nanpercentile(cov, 95)),
                     "covered_max": float(np.nanmax(cov)), "passed_median": float(np.nanmedian(pas)),
                     "share_tissue_verified": float((tiers == "tissue_verified").mean()),
                     "footprint_p90_median": float(np.nanmedian(fp)), "footprint_p90_max": float(np.nanmax(fp)),
                     "footprint_limit": float(np.nanmedian(lim))})
        print(rows[-1], flush=True)
    if a.no_write:
        return
    out = ROOT / "results" / "measurement_calibration"
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "keypoints.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
