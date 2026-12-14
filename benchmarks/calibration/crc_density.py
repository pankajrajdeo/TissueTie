"""The density proposer's test bed on the development pair crc_P1 with the features root disabled (no reference image is given, so
no image-feature candidate exists): the layer is planted with a known transform, the H&E is cropped, the python entry point
`propose.entry.align` runs, and the placement it chose is scored at 10x's eight keypoints (those inside the cropped H&E) and
tiered by the window measurement. Each planted case is compared with the unplanted run: it passes when the placement is
tiered as the unplanted one is. Three nulls (a layer of the same cells scattered uniformly over their support, a layer drawn
from a density with the layer's spectrum and random phases, a layer of the same cells in another section's position outside the
image) must give no density candidate above the chance level. Only crc_P1 is used."""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from crc_detector import D, HE_UM, PRE, XE_UM  # noqa: E402

CROP = 0.7


def similarity(scale=1.0, deg=0.0, t=(0.0, 0.0), about=(0.0, 0.0), flip=False):
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    a = np.array([[c, -s], [s, c]]) * scale @ (np.diag([-1.0, 1.0]) if flip else np.eye(2))
    m = np.eye(3)
    m[:2, :2] = a
    m[:2, 2] = np.asarray(about) + np.asarray(t) - a @ np.asarray(about)
    return m


def apply(m, xy):
    return np.asarray(xy, float) @ m[:2, :2].T + m[:2, 2]


def cases(centre):
    return {"unplanted": (similarity(), False), "rot30": (similarity(deg=30, about=centre), False),
            "rot135": (similarity(deg=135, about=centre), False), "rot200_flip": (similarity(deg=200, about=centre, flip=True), False),
            "flip": (similarity(about=centre, flip=True), False), "shift400": (similarity(t=(400.0, 0.0)), False),
            "scale1.1": (similarity(scale=1.1, about=centre), False), "scale0.9": (similarity(scale=0.9, about=centre), False),
            "crop70": (similarity(), True), "crop70_rot30": (similarity(deg=30, about=centre), True)}


def keypoint_error(rec, layer_kp, image_kp, inside):
    from tissuetie.transforms import apply_transform

    d = np.hypot(*(np.asarray(apply_transform(rec, layer_kp), float) - image_kp).T)[inside]
    return {"n": int(inside.sum()), "median_um": round(float(np.median(d)), 3) if len(d) else None,
            "max_um": round(float(d.max()), 3) if len(d) else None}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--only", default=None)
    ap.add_argument("--work", default=None)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    from tissuetie import cost, threads
    from tissuetie.propose import entry
    from tissuetie.propose import density
    from tissuetie.pyramid import open_pyramid
    from tissuetie.workflow import peak_rss_mb

    threads.STATE["threads"] = a.threads
    lm = pd.read_csv(D / f"{PRE}_he_imagealignment.csv")
    layer_kp, image_kp = lm[["fixedX", "fixedY"]].to_numpy(float) * XE_UM, lm[["alignmentX", "alignmentY"]].to_numpy(float) * HE_UM
    cells = pd.read_parquet(D / "cells.parquet", columns=["x_centroid", "y_centroid"]).to_numpy(float)
    nb = pd.read_parquet(D / "nucleus_boundaries.parquet")
    nuclei = nb.groupby("cell_id")[["vertex_x", "vertex_y"]].mean().to_numpy(float)
    he_path = D / f"{PRE}_he_image.ome.tif"
    with open_pyramid(he_path) as pyr:
        width_um, height_um = pyr.width * pyr.um_per_px, pyr.height * pyr.um_per_px
        crop_px = (int(CROP * pyr.width), int(CROP * pyr.height))
        crop_path = Path(a.work or out) / "he_crop70.tif"
        if not crop_path.exists():
            import tifffile

            tile = pyr.read(0, 0, crop_px[0], crop_px[1], 0)
            tifffile.imwrite(crop_path, np.ascontiguousarray(tile[..., :3]), photometric="rgb",
                             resolution=(1e4 / pyr.um_per_px, 1e4 / pyr.um_per_px), resolutionunit="CENTIMETER")
    centre = cells.mean(axis=0)
    crop_um = np.array(crop_px, float) * HE_UM
    rows = []
    plan = cases(centre)
    for label, (p, crop) in plan.items():
        if a.only and label not in a.only.split(","):
            continue
        cost.reset()
        layer, nuc = apply(p, cells), apply(p, nuclei)
        kp = apply(p, layer_kp)
        inside = (image_kp[:, 0] < crop_um[0]) & (image_kp[:, 1] < crop_um[1]) if crop else np.ones(len(image_kp), bool)
        t0 = time.time()
        res = entry.align(layer, None, crop_path if crop else he_path, he_um_per_px=HE_UM, nuclei_positions=nuc, pairing="same_section",
                          unit="cells", work_dir=Path(a.work) if a.work else None)
        wall = time.time() - t0
        from tissuetie.transforms import record_of

        final = record_of(res["transform"])
        density_ev = res["evidence"].get("density")
        dens = [c for c in res["candidates"] if str(c.get("name", "")).startswith("density")]
        rows.append({"case": label, "wall_s": round(wall, 1), "peak_rss_mb": peak_rss_mb(), "first_tier": res["first"]["tier"],
                     "tier": res["result"]["tier"], "kept": res["kept"], "proposer": res.get("proposer"),
                     "keypoint_error": keypoint_error(final, kp, image_kp, inside), "density": density_ev,
                     "density_candidates": [{k: c.get(k) for k in ("name", "tier", "residual_p90_um", "covered_share")} for c in dens],
                     "stages": cost.stages(), "needs_review": res.get("needs_review")})
        print(json.dumps({k: v for k, v in rows[-1].items() if k not in ("stages", "density_candidates")}, default=str), flush=True)
        (out / f"{label}.json").write_text(json.dumps(rows[-1], indent=1, default=str))
    rng = np.random.default_rng(7)
    lo, hi = cells.min(axis=0), cells.max(axis=0)
    nulls = {"scatter": rng.uniform(lo, hi, cells.shape)}
    p_n = density._null_points(cells - cells.mean(axis=0), rng) + cells.mean(axis=0)
    nulls["phase_random"] = p_n
    nulls["off_image"] = cells + np.array([width_um + 2000.0, 0.0])
    for label, layer in nulls.items():
        if a.only and label not in a.only.split(","):
            continue
        cost.reset()
        t0 = time.time()
        res = entry.align(layer, None, he_path, he_um_per_px=HE_UM, nuclei_positions=layer, pairing="same_section", unit="cells",
                          work_dir=Path(a.work) if a.work else None)
        dens = [c for c in res["candidates"] if str(c.get("name", "")).startswith("density")]
        rows.append({"case": f"null_{label}", "wall_s": round(time.time() - t0, 1), "tier": res["result"]["tier"],
                     "density": res["evidence"].get("density"), "density_candidates": [c.get("name") for c in dens], "stages": cost.stages()})
        print(json.dumps({k: v for k, v in rows[-1].items() if k != "stages"}, default=str), flush=True)
        (out / f"null_{label}.json").write_text(json.dumps(rows[-1], indent=1, default=str))
    pd.DataFrame(rows).to_csv(out / "density_crc_p1.tsv", sep="\t", index=False)


if __name__ == "__main__":
    main()
