"""Calibration of the measurement's tiers by simulation: the share of sections that reach each tier, by nucleus density,
detection misses, centroid noise and true shift; by the share of windows that are far off; and for sparse tissue. Every
number comes from the package's own `offsets.window_offset`, `align.section_block` and `align.tier` with the default
settings. Fixed seeds. Output: results/measurement_calibration/ (grid.csv, partial.csv, sparse.csv, peak_ratio.csv, block.csv, spurious.csv).
Run: env -u PYTHONPATH python benchmarks/calibration/simulate.py [--reps N] [--workers N]"""
import argparse
import csv
import itertools
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src")]

from tissuetie import align, offsets  # noqa: E402
from tissuetie.propose.nucleus_density import REPORT, WINDOW_UM, in_part  # noqa: E402
from tissuetie.settings import Settings  # noqa: E402

OUT = ROOT / "results" / "measurement_calibration"
WIN, MARGIN = WINDOW_UM, offsets.SEARCH_UM
DENSITIES = (500, 1000, 2000, 4000, 8000)
MISSES = (0.1, 0.3, 0.5)
NOISES = (0.5, 1.0, 1.5, 2.0)
SHIFTS = (0, 1, 2, 3, 5, 10, 30, "unrelated")
PARTIAL_SHARES = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7)
SPARSE_DENSITIES = (100, 200, 300, 500, 1000)
SEED = 20261210
SETTINGS = Settings()


SIDE = 2560.0


def field_section(rng, lam, miss, sig, shift_of=None, unrelated=False, side=SIDE, decoy=None):
    """A section: Poisson nuclei over a SIDE square seen by the H&E detector and the layer's detector (each misses a share
    and adds Gaussian centroid noise per axis), the layer displaced by SHIFT_OF(points); the report windows of the
    interior are measured with the package's own `window_records`, so sparse windows are pooled as in a real run."""
    truth = rng.uniform(0, side, (rng.poisson(lam * side * side), 2))
    he = truth[rng.random(len(truth)) >= miss]
    he = he + rng.normal(0, sig, he.shape)
    other = rng.uniform(0, side, (rng.poisson(lam * side * side), 2)) if unrelated else truth
    ly = other[rng.random(len(other)) >= miss]
    ly = ly + rng.normal(0, sig, ly.shape)
    if shift_of is not None:
        ly = ly + shift_of(ly)
    if decoy is not None:
        keys, mag = decoy
        k = np.array([tuple(r) in keys for r in np.floor(ly / WIN).astype(int)])
        ly = np.vstack([ly, ly[k] + [mag, 0.0], ly[k] + [mag + 0.8, 0.0]])

    def nuclei(pyr, x0, y0, margin):
        k = (he[:, 0] >= x0 - margin) & (he[:, 0] < x0 + WIN + margin) & (he[:, 1] >= y0 - margin) & \
            (he[:, 1] < y0 + WIN + margin)
        return he[k]

    align._he_nuclei = nuclei
    cells = np.arange(1, int(side // WIN) - 1)
    wins = [(cx * WIN, cy * WIN) for cx in cells for cy in cells if in_part(cx, cy, REPORT)]
    recs = align.window_records(None, ly, wins)
    blk = align.section_block(recs, True, SETTINGS)
    return blk, align.tier("same_section", "cells", blk, None, SETTINGS), recs


def direction(rng, mag):
    a = rng.uniform(0, 2 * np.pi)
    return mag * np.array([np.cos(a), np.sin(a)])


def cell_task(args):
    dens, miss, sig, shift, reps, idx = args
    tiers, covered, p90, fails, ambiguous, peak, scatter = [], [], [], [], [], [], []
    for rep in range(reps):
        rng = np.random.default_rng([SEED, idx, rep])
        unrelated = shift == "unrelated"
        d = direction(rng, 0.0 if unrelated else float(shift))
        blk, tr, recs = field_section(rng, dens * 1e-6, miss, sig, lambda p, d=d: np.tile(d, (len(p), 1)), unrelated)
        tiers.append(tr)
        covered.append(blk["covered_share"])
        p90.append(blk["residual_p90_um"] if blk.get("measured") else np.nan)
        scatter.append(blk.get("scatter_p90_um") or np.nan)
        fails.append(blk["n_inconclusive"] / max(blk["n_windows"], 1))
        ambiguous.append(blk["n_ambiguous"] / max(blk["n_windows"], 1))
        peak += [u["peak_ratio"] for u in recs["units"] if "peak_ratio" in u]
    t = np.array(tiers)
    return {"density_per_mm2": dens, "miss": miss, "sigma_each_side_um": sig, "true_shift_um": shift, "reps": reps,
            "share_nucleus_verified": float((t == "nucleus_verified").mean()),
            "share_tissue_or_better": float(np.isin(t, ("nucleus_verified", "tissue_verified")).mean()),
            "share_pending": float((t == "pending").mean()), "mean_covered_share": float(np.mean(covered)),
            "median_reported_p90_um": float(np.nanmedian(p90)) if np.isfinite(p90).any() else None,
            "median_nucleus_scatter_p90_um": float(np.nanmedian(scatter)) if np.isfinite(scatter).any() else None,
            "mean_share_windows_inconclusive": float(np.mean(fails)), "mean_share_windows_ambiguous": float(np.mean(ambiguous)),
            "median_peak_ratio": float(np.median(peak)) if peak else None,
            "p95_peak_ratio": float(np.percentile(peak, 95)) if peak else None}


def partial_task(args):
    dens, share, reps, idx = args
    tiers = []
    for rep in range(reps):
        rng = np.random.default_rng([SEED, 1000 + idx, rep])
        side_cells = int(SIDE // WIN)
        keys = [(i, j) for i in range(side_cells) for j in range(side_cells)]
        off = {keys[k] for k in rng.permutation(len(keys))[:int(round(share * len(keys)))]}
        d = direction(rng, 40.0)

        def shift_of(p, off=off, d=d):
            k = np.floor(p / WIN).astype(int)
            return np.array([d if (a, b) in off else (0.0, 0.0) for a, b in k])

        _, tr, _ = field_section(rng, dens * 1e-6, 0.2, 0.7, shift_of)
        tiers.append(tr)
    t = np.array(tiers)
    return {"density_per_mm2": dens, "share_of_windows_40um_off": share, "reps": reps,
            "share_nucleus_verified": float((t == "nucleus_verified").mean()),
            "share_tissue_or_better": float(np.isin(t, ("nucleus_verified", "tissue_verified")).mean())}


BLOCK_SHARE = 0.2
BLOCK_MAGNITUDES = (15.0, 100.0)
SPURIOUS_SHARE = 0.12
BLOCK_DENSITIES = (1000, 2000, 4000)


def block_task(args):
    """A coherent square block holding BLOCK_SHARE of the area displaced by MAG (15 um: inside the search range, 100 um:
    outside it): the coverage, the passed shares and the tier."""
    dens, mag, reps, idx = args
    rows = []
    for rep in range(reps):
        rng = np.random.default_rng([SEED, 4000 + idx, rep])
        half = np.sqrt(BLOCK_SHARE) * SIDE / 2
        c = rng.uniform(half, SIDE - half, 2)
        d = direction(rng, mag)

        def shift_of(p, c=c, d=d, half=half):
            inside = (np.abs(p - c) <= half).all(axis=1)
            return np.where(inside[:, None], d, 0.0)

        blk, tr, _ = field_section(rng, dens * 1e-6, 0.2, 0.7, shift_of)
        rows.append((blk["covered_share"], blk["passed_share_nucleus_level"], blk["passed_share_tissue_level"], tr))
    a = np.array([r[:3] for r in rows], float)
    t = np.array([r[3] for r in rows])
    return {"density_per_mm2": dens, "block_shift_um": mag, "block_share": BLOCK_SHARE, "reps": reps,
            "covered_share_median": float(np.median(a[:, 0])), "covered_share_p95": float(np.percentile(a[:, 0], 95)),
            "covered_share_max": float(a[:, 0].max()), "passed_nucleus_median": float(np.median(a[:, 1])),
            "passed_tissue_median": float(np.median(a[:, 2])),
            "share_nucleus_verified": float((t == "nucleus_verified").mean()),
            "share_tissue_or_better": float(np.isin(t, ("nucleus_verified", "tissue_verified")).mean())}


def spurious_task(args):
    """SPURIOUS_SHARE of the windows, picked at random, hold a decoy (two copies of their landmarks 35 um away, so the
    cross-correlation peaks there): without the neighbour test they are read at 35 um, with it they are resolved at the
    neighbours' offset. The tier and the share of windows resolved."""
    dens, reps, idx = args
    cov, tiers, resolved = [], [], []
    for rep in range(reps):
        rng = np.random.default_rng([SEED, 5000 + idx, rep])
        side_cells = int(SIDE // WIN)
        keys = [(i, j) for i in range(1, side_cells - 1) for j in range(1, side_cells - 1)]
        chosen = {keys[k] for k in rng.permutation(len(keys))[:int(round(SPURIOUS_SHARE * len(keys)))]}
        blk, tr, recs = field_section(rng, dens * 1e-6, 0.2, 0.7, decoy=(chosen, 35.0))
        cov.append(blk["covered_share"])
        resolved.append(blk["n_resolved_by_neighbours"] / max(blk["n_windows"], 1))
        tiers.append(tr)
    t = np.array(tiers)
    return {"density_per_mm2": dens, "windows_with_a_decoy_share": SPURIOUS_SHARE, "decoy_um": 35.0, "reps": reps,
            "covered_share_median": float(np.median(cov)), "share_resolved_median": float(np.median(resolved)),
            "share_pending": float((t == "pending").mean()), "share_nucleus_verified": float((t == "nucleus_verified").mean())}


def sparse_task(args):
    dens, reps, idx = args
    cover, tiers = [], []
    for rep in range(reps):
        rng = np.random.default_rng([SEED, 2000 + idx, rep])
        blk, tr, _ = field_section(rng, dens * 1e-6, 0.2, 0.7)
        cover.append(blk["covered_share"])
        tiers.append(tr)
    t = np.array(tiers)
    return {"density_per_mm2": dens, "reps": reps, "mean_covered_share": float(np.mean(cover)),
            "share_nucleus_verified": float((t == "nucleus_verified").mean()),
            "share_tissue_or_better": float(np.isin(t, ("nucleus_verified", "tissue_verified")).mean())}


def lattice_truth(rng, pitch, jitter, side=SIDE):
    g = np.arange(0, side, pitch)
    xy = np.stack(np.meshgrid(g, g), -1).reshape(-1, 2)
    return xy + rng.normal(0, jitter, xy.shape)


def peak_task(args):
    """The ratio of the second-best to the best separated peak of the summed density cross-correlation over exact windows
    of Poisson tissue and of a lattice with spacing PITCH (a period shorter than the search reach)."""
    kind, dens_or_pitch, reps, idx = args
    ratios, ambiguous = [], 0
    for rep in range(reps):
        rng = np.random.default_rng([SEED, 3000 + idx, rep])
        if kind == "poisson":
            truth = rng.uniform(0, SIDE, (rng.poisson(dens_or_pitch * 1e-6 * SIDE * SIDE), 2))
        else:
            truth = lattice_truth(rng, dens_or_pitch, 1.0)
        he = truth[rng.random(len(truth)) >= 0.3]
        ly = truth[rng.random(len(truth)) >= 0.3]
        he = he + rng.normal(0, 1.0, he.shape)
        ly = ly + rng.normal(0, 1.0, ly.shape)

        def nuclei(pyr, x0, y0, margin, he=he):
            k = (he[:, 0] >= x0 - margin) & (he[:, 0] < x0 + WIN + margin) & (he[:, 1] >= y0 - margin) & \
                (he[:, 1] < y0 + WIN + margin)
            return he[k]

        align._he_nuclei = nuclei
        cells = np.arange(1, int(SIDE // WIN) - 1)
        wins = [(cx * WIN, cy * WIN) for cx in cells for cy in cells if in_part(cx, cy, REPORT)]
        recs = align.window_records(None, ly, wins)
        r = [u["peak_ratio"] for u in recs["units"] if "peak_ratio" in u]
        ratios += r
        ambiguous += sum(x > offsets.PEAK_RATIO_MAX for x in r)
    a = np.array(ratios)
    return {"tissue": kind, "density_per_mm2_or_pitch_um": dens_or_pitch, "n_windows": int(len(a)),
            "median_ratio": float(np.median(a)), "p95_ratio": float(np.percentile(a, 95)),
            "p99_ratio": float(np.percentile(a, 99)), "max_ratio": float(a.max()),
            "share_windows_above_limit": ambiguous / max(len(a), 1), "limit": offsets.PEAK_RATIO_MAX}


def write(name, rows):
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / name, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=30)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    with Pool(a.workers) as pool:
        if a.only in ("", "grid"):
            grid = [(d, m, s, sh, a.reps, i) for i, (d, m, s, sh) in
                    enumerate(itertools.product(DENSITIES, MISSES, NOISES, SHIFTS))]
            write("grid.csv", pool.map(cell_task, grid, chunksize=1))
        if a.only in ("", "partial"):
            tasks = [(d, s, a.reps, i) for i, (d, s) in enumerate(itertools.product((1000, 2000, 4000), PARTIAL_SHARES))]
            write("partial.csv", pool.map(partial_task, tasks, chunksize=1))
        if a.only in ("", "block"):
            tasks = [(d, m, a.reps, i) for i, (d, m) in enumerate(itertools.product(BLOCK_DENSITIES, BLOCK_MAGNITUDES))]
            write("block.csv", pool.map(block_task, tasks, chunksize=1))
        if a.only in ("", "spurious"):
            write("spurious.csv", pool.map(spurious_task, [(d, a.reps, i) for i, d in enumerate(BLOCK_DENSITIES)], chunksize=1))
        if a.only in ("", "peak"):
            tasks = [("poisson", d, max(a.reps // 3, 5), i) for i, d in enumerate(DENSITIES)] + \
                    [("lattice", p, max(a.reps // 3, 5), 10 + i) for i, p in enumerate((15.0, 20.0, 30.0, 40.0))]
            write("peak_ratio.csv", pool.map(peak_task, tasks, chunksize=1))
        if a.only in ("", "sparse"):
            write("sparse.csv", pool.map(sparse_task, [(d, max(a.reps // 3, 5), i) for i, d in enumerate(SPARSE_DENSITIES)],
                                         chunksize=1))


if __name__ == "__main__":
    main()
