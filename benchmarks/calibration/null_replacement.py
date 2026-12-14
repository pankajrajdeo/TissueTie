"""The false-replacement rate of the paired SELECT comparisons on a null section: the start and K candidates read the same windows and
differ only by independent measurement noise, so any candidate kept over the start is a false replacement. `choose_candidate` picks
among the candidates and `keep_decision` compares the pick with the start, exactly as `align.search` does, with the paired
bootstrap bound at level 0.05 divided by the K candidates compared. Output `null_replacement_per_rival.tsv`: one row per number
of candidates K, the number of simulated sections, the number kept and the rate."""
import argparse
import csv
from pathlib import Path

import numpy as np

from tissuetie import align, offsets
from tissuetie.settings import Settings

WINDOWS = 40
SECTIONS = 400


STRIDE = 1


def read(tier: str, errors: np.ndarray, covered: float = 0.95) -> dict:
    n = len(errors)
    recs = {"x": (np.arange(n) % 8) * 160.0 * STRIDE, "y": (np.arange(n) // 8) * 160.0 * STRIDE, "state": np.full(n, offsets.MEASURED),
            "err": errors}
    block = {"measured": True, "covered_share": covered, "passed_share_nucleus_level": 1.0, "passed_share_tissue_level": 1.0,
             "observed_p90_um": float(np.percentile(errors, 90))}
    return {"tier": tier, "nucleus": block, "cells": None, "records": {"nucleus": recs}}


def null_section(rng: np.random.Generator, k: int, windows: int = WINDOWS) -> tuple[dict, list]:
    local = rng.normal(0, 1.2, (windows, 2))
    def draw():
        return np.hypot(*(local + rng.normal(0, 0.8, (windows, 2))).T)
    start = read("nucleus_verified", draw())
    return start, [read("nucleus_verified", draw()) for _ in range(k)]


def replaced(rng: np.random.Generator, k: int, seed: int) -> bool:
    start, cands = null_section(rng, k)
    tried = [{"candidate": f"start+{name}", "flexibility": align.flexibility(f"start+{name}"), "tier": c["tier"],
              "score": list(align._score(c)), "transform": {"matrix": np.eye(3).tolist()}}
             for name, c in zip(("translation", "similarity", "affine", "translation+warp") * 4, cands)]
    pick = align.choose_candidate(tried, cands, list(range(len(tried))), seed, Settings().nucleus_residual_um)
    if pick is None:
        return False
    return bool(align.keep_decision(start, cands[pick], seed, rivals=k)[0])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--sections", type=int, default=SECTIONS)
    ap.add_argument("--stride", type=int, default=1, help="spacing of the windows in window sides; 2 spreads the 40 windows over "
                    "about three times as many 4 by 4 blocks, as the SELECT windows of a real section are")
    a = ap.parse_args()
    global STRIDE
    STRIDE = a.stride
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for k in range(1, 9):
        rng = np.random.default_rng(1000 + k)
        kept = sum(replaced(rng, k, s) for s in range(a.sections))
        rows.append({"candidates": k, "sections": a.sections, "kept": kept, "false_replacement_rate": round(kept / a.sections, 4)})
        print(rows[-1], flush=True)
    name = "null_replacement_per_rival.tsv" if a.stride == 1 else f"null_replacement_per_rival_stride{a.stride}.tsv"
    with open(out / name, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
