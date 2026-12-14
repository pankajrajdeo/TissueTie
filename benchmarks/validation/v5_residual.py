import csv
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "comparators", "common"))
import geom as G


def truth(inputs, planted):
    inp = json.load(open(inputs))
    z = np.load(inp["reference"]["points_npz"])
    layer0, exp0 = np.asarray(z["layer_um"], float), np.asarray(z["image_um"], float)
    chain = G.Chain(None, G.Planted(planted, inp["layer_extent_um"], seed=0), inp["layer_extent_um"])
    keep = np.ones(len(layer0), bool) if planted == "none" else chain.keep(layer0)
    return exp0[keep]


def main():
    runs, inputs, out = sys.argv[1], sys.argv[2], sys.argv[3]
    rows = []
    for tool in ("wsireg", "elastix", "valis"):
        for setting in ("default", "recommended"):
            for planted in ("rot30", "scale1.1", "none"):
                path = f"{runs}/{tool}/{setting}/{planted}/heart/mapped.npy"
                if not os.path.exists(path):
                    continue
                mapped = np.load(path)
                expect = truth(inputs, planted)
                if len(mapped) != len(expect):
                    continue
                d = mapped - expect
                design = np.c_[mapped, np.ones(len(mapped))]
                coef, *_ = np.linalg.lstsq(design, expect, rcond=None)
                lin = coef[:2].T
                sv = np.linalg.svd(lin, compute_uv=False)
                resid = expect - design @ coef
                rows.append({"tool": tool, "setting": setting, "planted": planted, "mean_dx_um": round(float(d[:, 0].mean()), 2),
                             "mean_dy_um": round(float(d[:, 1].mean()), 2), "std_about_mean_um": round(float(np.hypot(*(d - d.mean(0)).T).std()), 2),
                             "p90_um": round(float(np.percentile(np.hypot(*d.T), 90)), 2),
                             "affine_rotation_deg": round(float(np.degrees(np.arctan2(lin[1, 0], lin[0, 0]))), 3),
                             "affine_scale_x_y": f"{sv[0]:.4f} {sv[1]:.4f}",
                             "p90_after_best_affine_um": round(float(np.percentile(np.hypot(*resid.T), 90)), 2)})
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    print(len(rows), "rows")


if __name__ == "__main__":
    main()
