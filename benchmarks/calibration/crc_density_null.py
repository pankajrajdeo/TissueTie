"""The chance level of the density proposer's coarse search on crc_P1: the best masked correlation over every pose for the real
layer and for layers that cannot match the image (cells scattered uniformly over the layer's support, cells drawn from a density with
the layer's spectrum and random phases), each against the chance level estimated from one to three phase-randomised draws of the
same layer over the null pose subset (every NULL_ROTATION_STEP_DEG). NULL_FACTOR is chosen from this table. Only crc_P1 is used."""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from crc_detector import D, PRE  # noqa: E402


def best(density, fixed, p, poses):
    found = density._coarse(fixed, p, poses, density.COARSE_UM, np.zeros(2))
    return max(r["ncc"] for r in found) if found else 0.0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--draws", type=int, default=3)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    from scipy import fft, ndimage

    from tissuetie import cost, threads
    from tissuetie.propose import density
    from tissuetie.pyramid import open_pyramid
    from tissuetie.tissue import POROUS, find_tissue

    threads.STATE["threads"] = a.threads
    cells = pd.read_parquet(D / "cells.parquet", columns=["x_centroid", "y_centroid"]).to_numpy(float)
    p = cells - cells.mean(axis=0)
    rows = []
    with open_pyramid(D / f"{PRE}_he_image.ome.tif") as pyr:
        tissue = find_tissue(pyr, POROUS)
        coarse_he = density.he_map(pyr, density.COARSE_UM)
        mask = density._tissue_at(tissue, density.COARSE_UM, coarse_he.shape)
        reach = float(np.sqrt((p ** 2).sum(axis=1)).max()) * 1.1
        side = int(np.ceil(2 * reach / density.COARSE_UM)) + 4
        shape = (fft.next_fast_len(coarse_he.shape[0] + side), fft.next_fast_len(coarse_he.shape[1] + side))
        fixed = density._Fixed(ndimage.gaussian_filter(coarse_he, density.SMOOTH_PX), mask, shape)
        poses = density._pose_list([("start", np.eye(2))])
        print("poses", len(poses), "null poses", len(density.null_pose_list(poses)), flush=True)
        rng = np.random.default_rng(11)
        layers = {"real": p}
        for k in range(3):
            q = density._null_points(p, rng)
            layers[f"phase_random_{k}"] = q - q.mean(axis=0)
        for k in range(2):
            q = rng.uniform(p.min(0), p.max(0), p.shape)
            layers[f"scatter_{k}"] = q - q.mean(axis=0)
        for name, layer in layers.items():
            t0 = time.time()
            b = best(density, fixed, layer, poses)
            draws = [best(density, fixed, (lambda q: q - q.mean(axis=0))(density._null_points(layer, np.random.default_rng(100 + k))), density.null_pose_list(poses)) for k in range(a.draws)]
            row = {"layer": name, "best_coarse_ncc": round(b, 4), "chance_draws": [round(x, 4) for x in draws],
                   "chance_mean": round(float(np.mean(draws)), 4), "chance_max": round(float(np.max(draws)), 4),
                   "ratio_to_mean": round(b / float(np.mean(draws)), 3), "ratio_to_max": round(b / float(np.max(draws)), 3),
                   "wall_s": round(time.time() - t0, 1)}
            rows.append(row)
            print(json.dumps(row), flush=True)
    pd.DataFrame(rows).to_csv(out / "density_null.tsv", sep="\t", index=False)


if __name__ == "__main__":
    main()
