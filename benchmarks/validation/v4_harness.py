import json
import os
import shutil
import subprocess
import sys
import time

import numpy as np

import v4_common as C

PY = "<work>/venvs/tt_pkg_936bc65f/bin"
SHIM = f"{C.V45}/itk_shim"


class Stop(BaseException):
    pass


def build_bundle(inp, planted, stage):
    import pandas as pd
    import tifffile

    nat = inp["native"]
    shutil.rmtree(stage, ignore_errors=True)
    os.makedirs(stage + "/morphology_focus")
    he_um, xe_um = float(nat["he_native_um_per_px"]), float(nat["dapi_native_um_per_px"])
    if planted == "none":
        for f, dst in (("nucleus_boundaries.parquet", "nucleus_boundaries.parquet"), ("cells.parquet", "cells.parquet"),
                       ("experiment.xenium", "experiment.xenium"), ("morphology_focus_0000.ome.tif", "morphology_focus/morphology_focus_0000.ome.tif")):
            os.symlink(nat["dapi_native"] if f.startswith("morphology_focus") else f"{nat['xenium_dir']}/{f}", f"{stage}/{dst}")
    else:
        ext = inp["orig_layer_extent_um"]
        chain = C.G.Chain(None, C.G.Planted(planted, ext, seed=0), ext)
        cells = pd.read_parquet(f"{nat['xenium_dir']}/cells.parquet")
        xy = cells[["x_centroid", "y_centroid"]].to_numpy(float)
        fwd, keep = chain.forward(xy), chain.keep(xy)
        cells["x_centroid"], cells["y_centroid"] = fwd[:, 0], fwd[:, 1]
        cells = cells[keep]
        cells.to_parquet(f"{stage}/cells.parquet")
        nb = pd.read_parquet(f"{nat['xenium_dir']}/nucleus_boundaries.parquet")
        nb = nb[nb["cell_id"].isin(set(cells["cell_id"]))].copy()
        v = chain.forward(nb[["vertex_x", "vertex_y"]].to_numpy(float))
        nb["vertex_x"], nb["vertex_y"] = v[:, 0], v[:, 1]
        nb.to_parquet(f"{stage}/nucleus_boundaries.parquet")
        os.symlink(f"{nat['xenium_dir']}/experiment.xenium", f"{stage}/experiment.xenium")
        mol = tifffile.imread(inp["mol"])
        wm = float(inp["mol_px_um"][0])
        tifffile.imwrite(f"{stage}/morphology_focus/morphology_focus_0000.ome.tif", mol.astype(np.uint16), ome=True,
                         metadata={"axes": "YX", "PhysicalSizeX": wm, "PhysicalSizeY": wm, "PhysicalSizeXUnit": "um", "PhysicalSizeYUnit": "um"},
                         tile=(512, 512), compression="zlib")
        xe_um = wm
    return nat["he_native"], he_um, xe_um


def measure_in_process(stage, he, he_um, xe_um, section, stored, pts, expect, work):
    from tissuetie import threads, workflow
    from tissuetie.align import strip
    from tissuetie.propose import run as proposers
    from tissuetie.propose.nucleus_density import REPORT

    threads.configure(8)
    found = {}
    original = proposers.run

    def probe(t):
        t0 = time.perf_counter()
        fp = proposers._footprint(t)
        found["footprint_wall_s"] = round(time.perf_counter() - t0, 2)
        if fp:
            first = fp[0]
            found["footprint"] = {"name": first.name, "coarse_iou": first.evidence["coarse_iou"], "transform": first.transform}
        measured = {}
        for key, rec in (("footprint", found.get("footprint", {}).get("transform")),
                         ("features", (stored.get("features") or {}).get("transform")),
                         ("nopolish", (stored.get("nopolish") or {}).get("transform"))):
            if rec is None:
                continue
            r = strip(proposers._on(t, rec, REPORT))
            measured[key] = {"tier": r["tier"], "residual_p90_um": r["residual_p90_um"]}
        found["measured"] = measured
        raise Stop()

    proposers.run = probe
    try:
        workflow.align_pair(work + "/probe", molecular=stage, image=he, um_per_px=he_um, reference=stage + "/morphology_focus/morphology_focus_0000.ome.tif",
                            reference_um_per_px=xe_um, section=section, overlay=False, elastic=False)
    except Stop:
        pass
    finally:
        proposers.run = original
    from tissuetie import cost
    found["tissue_mask_s"] = next((s["wall_s"] for s in cost.stages() if s["stage"] == "tissue_mask"), None)
    if found.get("footprint"):
        found["footprint"]["error"] = C.error_of(found["footprint"]["transform"], pts, expect)
    return found


def run_elastic(stage, he, he_um, xe_um, section, work):
    proj = work + "/elastic_project"
    shutil.rmtree(proj, ignore_errors=True)
    cmd = [f"{PY}/tissuetie", "--threads", "8", "align", stage, "--image", he, "--um-per-px", str(he_um), "--out", proj, "--section", section,
           "--reference", stage + "/morphology_focus/morphology_focus_0000.ome.tif", "--reference-um-per-px", str(xe_um), "--no-overlay", "--elastic"]
    env = dict(os.environ, PYTHONPATH=SHIM)
    t0 = time.perf_counter()
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    wall = round(time.perf_counter() - t0, 1)
    open(work + "/elastic.log", "w").write(r.stdout[-6000:] + "\n" + r.stderr[-4000:])
    return proj, wall, r.returncode, (r.stderr.strip().splitlines() or r.stdout.strip().splitlines() or [""])[-1][:300]


def main():
    key, section = sys.argv[1], sys.argv[2]
    if os.path.exists(f"{C.V45}/out/{key}__{section}.json"):
        print("present, not rerun:", key, section)
        return
    planted = next(p for k, p, _ in C.STARTS if k == key)
    stored = json.load(open(f"{C.V45}/stored.json"))[f"{key}|{section}"]
    root = stored["run_dir"]
    inp = json.load(open(root + "/inputs_run.json"))
    work = f"{C.V45}/work/{key}/{section}"
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    pts, expect = C.truth(section, planted)
    stage = work + "/bundle"
    he, he_um, xe_um = build_bundle(inp, planted, stage)
    out = {"section": section, "start": key, "planted": planted}
    out.update(measure_in_process(stage, he, he_um, xe_um, section, stored, pts, expect, work))
    proj, wall, code, err = run_elastic(stage, he, he_um, xe_um, section, work)
    out["elastic"] = {"wall_s": wall, "exit": code}
    folder = f"{proj}/sections/{section}/layer"
    if code == 0 and os.path.exists(folder + "/transform.json"):
        from tissuetie.frames import record_from_doc
        doc = json.load(open(folder + "/transform.json"))
        meas = json.load(open(folder + "/measurement.json"))
        out["elastic"].update(C.error_of(record_from_doc(doc), pts, expect))
        out["elastic"].update({"tier": doc["tier"], "proposer": doc["proposer"], "align_wall_s": meas.get("wall_s"),
                               "evidence_elastic": (meas.get("proposer_evidence") or {}).get("elastic"),
                               "candidate_names": [c["name"] for c in meas.get("candidates", [])],
                               "warp": bool(doc.get("warp")), "polished": "polish" in (meas.get("proposer_evidence") or {})})
    else:
        out["elastic"]["error"] = err
    os.makedirs(f"{C.V45}/out", exist_ok=True)
    json.dump(out, open(f"{C.V45}/out/{key}__{section}.json", "w"), indent=1, default=str)
    shutil.rmtree(work, ignore_errors=True)
    print(json.dumps({"start": key, "section": section, "elastic": {k: out["elastic"].get(k) for k in ("p90_um", "tier", "wall_s", "error")}}))


if __name__ == "__main__":
    main()
