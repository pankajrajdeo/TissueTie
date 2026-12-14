"""Run `tissuetie align` on the development pair crc_P1 (10x Xenium colon, morphology image as the reference) and score the
placement at 10x's eight keypoints with the comparators' scorer. Only crc_P1 is used for development; the other 10x pairs are
scored pairs and are never run here."""
import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

D = Path("<benchmark_archive>/sets/crc_P1")
PRE = "Xenium_V1_Human_Colon_Cancer_P1_CRC_Add_on_FFPE"
HE_UM, XE_UM = 0.2737768, 0.2125


def landmarks():
    lm = pd.read_csv(D / f"{PRE}_he_imagealignment.csv")
    return lm[["fixedX", "fixedY"]].to_numpy(float) * XE_UM, lm[["alignmentX", "alignmentY"]].to_numpy(float) * HE_UM


def score(rec, layer, image):
    from tissuetie.transforms import apply_transform

    d = np.hypot(*(np.asarray(apply_transform(rec, layer), float) - image).T)
    return {"n": int(len(d)), "median_um": round(float(np.median(d)), 3), "p90_um": round(float(np.percentile(d, 90)), 3),
            "max_um": round(float(d.max()), 3), "per_point_um": [round(float(x), 2) for x in d]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--mode", choices=("none", "truth"), default="none")
    ap.add_argument("--no-reference", action="store_true")
    ap.add_argument("--threads", default="8")
    ap.add_argument("--indep", default=None)
    ap.add_argument("--no-polish", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    shutil.rmtree(out, ignore_errors=True)
    stage = out / "bundle"
    (stage / "morphology_focus").mkdir(parents=True)
    for f, dst in (("nucleus_boundaries.parquet",) * 2, ("cells.parquet",) * 2, ("experiment.xenium",) * 2,
                   ("morphology_focus_0000.ome.tif", "morphology_focus/morphology_focus_0000.ome.tif")):
        os.symlink(D / f, stage / dst)
    cmd = ["--threads", a.threads, "align", str(stage), "--image", str(D / f"{PRE}_he_image.ome.tif"), "--um-per-px", str(HE_UM),
           "--out", str(out / "project"), "--section", "crc_P1", "--no-overlay"]
    if not a.no_reference:
        cmd += ["--reference", str(stage / "morphology_focus/morphology_focus_0000.ome.tif"), "--reference-um-per-px", str(XE_UM)]
    if a.mode == "truth":
        shutil.copy(D / f"{PRE}_he_imagealignment.csv", out / "truth_alignment.csv")
        cmd += ["--alignment", str(out / "truth_alignment.csv")]
    from tissuetie.cli import main as cli
    if a.no_polish:
        from tissuetie import polish as polish_module

        polish_module.polish = lambda *args, **kw: None

    t0 = time.time()
    code = cli(cmd)
    wall = time.time() - t0
    folder = out / "project/sections/crc_P1/layer"
    doc = json.loads((folder / "transform.json").read_text())
    m = json.loads((folder / "measurement.json").read_text())
    from tissuetie.project import record_from_doc

    layer, image = landmarks()
    from tissuetie import cost
    from tissuetie.workflow import peak_rss_mb

    res = {"exit": code, "wall_s": round(wall, 1), "peak_rss_mb": peak_rss_mb(), "stages": cost.stages(), "tier": doc.get("tier"), "proposer": doc.get("proposer"), "source": doc.get("source"),
           "reason": doc.get("reason"), "landmark_error": score(record_from_doc(doc), layer, image),
           "chosen": (m.get("search") or {}).get("chosen"), "needs_review": m.get("needs_review"), "notes": m.get("notes"),
           "candidates": [{k: c.get(k) for k in ("name", "candidate", "proposer", "tier", "residual_p90_um", "covered_share")}
                          for c in m.get("candidates") or []]}
    def turn_scale(matrix):
        a = np.asarray(matrix, float)[:2, :2]
        sv = np.linalg.svd(a, compute_uv=False)
        return {"rotation_deg": round(float(np.degrees(np.arctan2(a[1, 0], a[0, 0]))), 4),
                "scale": round(float(np.sqrt(abs(np.linalg.det(a)))), 6), "det_sign": float(np.sign(np.linalg.det(a))),
                "singular_values": [round(float(v), 6) for v in sv]}

    res["roots"] = {c["name"]: turn_scale(c["transform"]["matrix"]) for c in m.get("candidates") or []
                    if c.get("name", "").startswith("features.") and (c.get("transform") or {}).get("matrix")}
    res["final_turn_scale"] = turn_scale(record_from_doc(doc)["matrix"])
    start = m.get("start") or {}
    if start.get("transform"):
        res["start_landmark_error"] = score(start["transform"], layer, image)
    res["polish"] = (m.get("proposer_evidence") or {}).get("polish")
    if a.indep:
        import subprocess

        from tissuetie.transforms import apply_transform

        frame = pd.read_parquet(D / "nucleus_boundaries.parquet", columns=["cell_id", "vertex_x", "vertex_y"])
        xy = frame.groupby("cell_id")[["vertex_x", "vertex_y"]].mean().to_numpy(float)
        np.save(out / "placed.npy", np.asarray(apply_transform(record_from_doc(doc), xy), float))
        got = subprocess.run([sys.executable, str(Path(a.indep) / "indep_score.py"), "--seg_npz", str(Path(a.indep) / "indep_crc_P1_nuclei.npz"),
                              "--placed", str(out / "placed.npy")], capture_output=True, text=True)
        res["independent"] = (got.stdout or got.stderr).strip()[-600:]
    (out / "result.json").write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps({k: v for k, v in res.items() if k not in ("candidates", "notes")}, default=str)[:1500])
    return 0


if __name__ == "__main__":
    sys.exit(main())
