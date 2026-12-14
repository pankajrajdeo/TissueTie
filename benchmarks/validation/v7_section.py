import argparse
import csv
import glob
import json
import os
import re
import shutil
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import v1_section as S

TT = "<work>"
CMP = TT + "/comparators"
V7 = TT + "/validation/V7"
TOOLS = ["accredit", "cv_sift", "elastix", "histoalign", "histology_align", "palom", "pharaoh", "valis", "wsireg", "tissuetie"]
AFFINE_TOLERANCE_UM = 0.5
PROJECTIVE_TOLERANCE = 1e-12


def to3(M):
    M = np.asarray(M, float)
    return M if M.shape == (3, 3) else np.vstack([M, [0, 0, 1]])


def apply(M, xy):
    M = to3(M)
    h = np.c_[xy, np.ones(len(xy))] @ M.T
    return h[:, :2] / h[:, 2:3]


def fit_affine(src, dst):
    A = np.c_[src, np.ones(len(src))]
    X, *_ = np.linalg.lstsq(A, dst, rcond=None)
    M = np.eye(3)
    M[:2, :2] = X[:2].T
    M[:2, 2] = X[2]
    return M


def vendor_matrix(inp):
    nat = inp["native"]
    csvs = glob.glob(f"{nat['xenium_dir']}/*imagealignment.csv")
    if not csvs:
        return None, None
    try:
        G = np.loadtxt(csvs[0], delimiter=",")
        G = to3(G) if G.shape in ((2, 3), (3, 3)) else None
    except ValueError:
        G = None
    if G is None:
        return None, None
    he, mol = float(nat["he_native_um_per_px"]), float(nat["dapi_native_um_per_px"])
    return np.diag([he, he, 1.0]) @ np.linalg.inv(G) @ np.diag([1 / mol, 1 / mol, 1.0]), csvs[0]


def expected_points(inp, layer, Mv):
    ref = inp["reference"]
    arrays = None
    if ref["kind"] == "landmarks":
        arrays = (np.asarray(ref["layer_um"], float), np.asarray(ref["image_um"], float))
    elif os.path.exists(ref.get("points_npz", "")):
        z = np.load(ref["points_npz"])
        arrays = (z["layer_um"], z["image_um"])
    if arrays is not None:
        from scipy.spatial import cKDTree
        d, idx = cKDTree(arrays[0]).query(layer)
        if d.max() < 1e-6:
            return arrays[1][idx], "reference file"
    if Mv is not None:
        return apply(Mv, layer), "vendor matrix of the alignment csv"
    return None, None


def displacement(M, layer, expect):
    d = np.hypot(*(apply(M, layer) - expect).T)
    return float(np.percentile(d, 90)), float(np.median(d))


def derive(rdir, res, inp_run, layer, start):
    out = {"matrix_source": None, "matrix": None, "affine_fit_max_um": None, "projective_term": None, "reason": None}
    M = res.get("matrix_um")
    if M is not None:
        M = np.asarray(M, float)
        proj = float(max(abs(M[2, 0]), abs(M[2, 1])))
        out["projective_term"] = proj
        if start == "B":
            M = M @ to3(inp_run["base_um"])
        if proj > PROJECTIVE_TOLERANCE:
            mapped = apply(M, layer)
            A = fit_affine(layer, mapped)
            out["affine_surrogate_max_um"] = float(np.hypot(*(apply(A, layer) - mapped).T).max())
            out["reason"] = f"the stored matrix is a homography (projective term {proj:.3g}); `check` reads an affine record only"
            out["matrix_source"] = "matrix_um"
            return out
        out["matrix_source"] = "matrix_um" + (" composed with the start-B base" if start == "B" else "")
        out["matrix"] = to3(M)[:2].tolist()
        return out
    for name, label in (("mapped_aux.npy", "mapped_aux.npy: the tool's global affine stage"), ("mapped.npy", "mapped.npy")):
        f = f"{rdir}/{name}"
        if os.path.exists(f):
            tgt = np.load(f)
            if len(tgt) != len(layer):
                continue
            A = fit_affine(layer, tgt)
            err = float(np.hypot(*(apply(A, layer) - tgt).T).max())
            out["matrix_source"] = f"affine fitted to {label}"
            out["affine_fit_max_um"] = err
            if err > AFFINE_TOLERANCE_UM:
                out["reason"] = f"the stored mapping is not an affine map within {AFFINE_TOLERANCE_UM} um (largest departure {err:.3g} um)"
                return out
            out["matrix"] = A[:2].tolist()
            return out
    out["reason"] = "no global matrix and no stored mapped points"
    return out


def gate_raw(tool, rdir, res):
    g = {}
    try:
        if tool == "histology_align":
            m = re.search(r"its own QC grade (\w+): ?(.*)$", res.get("notes", ""))
            g["gate_label"] = m.group(1) if m else None
            g["gate_detail"] = m.group(2) if m else None
        elif tool == "accredit":
            raw = json.load(open(f"{rdir}/raw.json"))
            g["gate_label"] = None if raw.get("qcs") is None else float(raw["qcs"])
        elif tool == "histoalign":
            import pandas as pd
            ha = f"{rdir}/ha_out"
            q = json.load(open(f"{ha}/qc_final.json"))["summary"]
            gl = json.load(open(f"{ha}/cache/global.json"))
            reg = pd.read_csv(f"{ha}/per_region_alignment_qc.csv")
            n_regions = len(gl["pieces"])
            n_rejected = int((reg.transform_used != "refined").sum())
            flags = []
            if q.get("median_um") is not None and q["median_um"] > 1.0:
                flags.append("median > 1 um")
            if q.get("n_tiles") and (q.get("n_tiles_chance") or 0) / q["n_tiles"] > 0.05:
                flags.append("many squares at chance")
            if n_regions and n_rejected / n_regions > 0.2:
                flags.append("refinement rejected in many regions")
            g["gate_label"] = "; ".join(flags) if flags else "no flag"
            g["gate_detail"] = json.dumps({"median_um": q.get("median_um"), "p90_um": q.get("p90_um"), "n_tiles": q.get("n_tiles"), "n_tiles_chance": q.get("n_tiles_chance"), "n_regions": n_regions, "n_rejected": n_rejected})
        elif tool == "pharaoh":
            lines = [ln.strip() for ln in open(f"{rdir}/pharaoh.log", errors="replace") if "[Stage8]" in ln and ("accepted=" in ln or "holdout" in ln)]
            g["gate_label"] = None
            g["gate_detail"] = " | ".join(lines)[:600] or None
    except Exception as exc:
        g["gate_label"] = None
        g["gate_error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    return g


def cell_rows(sid, set_name, settings):
    for tool in TOOLS:
        setting = settings[tool]
        for start in ("A", "B"):
            yield tool, setting, start, f"{CMP}/work/runs/{set_name}/{tool}/{setting}/{start}/none/{sid}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--section", required=True)
    ap.add_argument("--sections", required=True)
    ap.add_argument("--settings", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default=None)
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    rows = [ln.rstrip("\n").split("\t") for ln in open(a.sections) if ln.strip()]
    sid, set_name, cohort = next(r for r in rows if r[0] == a.section)[:3]
    settings = {r["tool_id"]: r["setting"] for r in csv.DictReader(open(a.settings), delimiter="\t")}
    only = set(a.only.split(",")) if a.only else None
    os.makedirs(a.out, exist_ok=True)
    path = f"{a.out}/{sid}{a.tag}.jsonl"
    done = {(r["tool_id"], r["start"]) for r in map(json.loads, open(path))} if os.path.exists(path) else set()
    work = f"{V7}/work/{sid}{a.tag}"
    os.makedirs(work, exist_ok=True)
    from tissuetie import memory, threads
    memory.tune()
    threads.configure("8")
    first = next(d + "/inputs_run.json" for t, s, st, d in cell_rows(sid, set_name, settings) if os.path.exists(d + "/inputs_run.json"))
    inp0 = json.load(open(first))
    nat = inp0["native"]
    sec = type("Sec", (), {})()
    sec.id, sec.xdir, sec.he, sec.um = sid, nat["xenium_dir"], nat["he_native"], float(nat["he_native_um_per_px"])
    Mv, csv_path = vendor_matrix(inp0)
    ctx = S.Context(sec, work)
    base = S.base_bundle(sec, work)

    def measure(record, label_row):
        info = {"record": record, "bundle": base}
        label_row["cli"] = S.run_cli(sec, info, [])
        if label_row["cli"]["exit"] == 124:
            label_row["inproc"] = {"error": "not run: the command timed out"}
            return
        try:
            label_row["inproc"] = S.inproc(ctx, info, [])
        except Exception as exc:
            label_row["inproc"] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}

    def emit(row):
        with open(path, "a") as f:
            f.write(json.dumps(row) + "\n")

    if csv_path and ("explorer", "-") not in done and (only is None or "explorer" in only):
        row = {"section": sid, "cohort": cohort, "set": set_name, "tool_id": "explorer", "start": "-", "status": "ok", "matrix_source": "10x Explorer alignment csv, the documented `check` route", "csv": os.path.basename(csv_path)}
        try:
            from tissuetie.propose import readers
            from tissuetie.propose.supplied import explorer_candidates
            cand = explorer_candidates(readers.read_explorer_matrix(csv_path), float(nat["dapi_native_um_per_px"]), sec.um)[0]
            row["route_matrix"] = np.asarray(cand.transform["matrix"], float)[:2].tolist()
            measure(csv_path, row)
        except Exception as exc:
            row["status"] = "check_failed"
            row["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
        emit(row)
    for tool, setting, start, rdir in cell_rows(sid, set_name, settings):
        if (tool, start) in done or (only is not None and f"{tool}:{start}" not in only):
            continue
        row = {"section": sid, "cohort": cohort, "set": set_name, "tool_id": tool, "setting": setting, "start": start}
        try:
            if not os.path.exists(rdir + "/result.json"):
                row["status"] = "not_run"
                emit(row)
                continue
            res = json.load(open(rdir + "/result.json"))
            row.update(stored_status=res.get("status"), nonrigid=res.get("nonrigid"), stored_p90_um=res.get("p90_um"), stored_median_um=res.get("median_um"), stored_aux_p90_um=res.get("aux_p90_um"), stored_aux_median_um=res.get("aux_median_um"), start_p90_um=res.get("start_p90_um"), run_wall_s=res.get("wall_s"), error=res.get("error"))
            if res.get("status") != "ok":
                row["status"] = res.get("status")
                emit(row)
                continue
            row.update(gate_raw(tool, rdir, res))
            inp_run = json.load(open(rdir + "/inputs_run.json"))
            layer = np.load(rdir + "/layer_raw.npy")
            d = derive(rdir, res, inp_run, layer, start)
            row.update(d)
            expect, how = expected_points(inp_run, layer, Mv)
            if expect is not None and d["matrix"] is not None:
                row["recomputed_p90_um"], row["recomputed_median_um"] = displacement(d["matrix"], layer, expect)
                row["recomputed_reference"] = how
            if d["matrix"] is None:
                row["status"] = "not_expressible"
                emit(row)
                continue
            if tool == "tissuetie":
                row["status"] = "reference_not_checked"
                emit(row)
                continue
            rec = f"{work}/record_{tool}_{start}.json"
            json.dump({"matrix": d["matrix"], "source": "supplied"}, open(rec, "w"))
            row["status"] = "ok"
            measure(rec, row)
            if row["cli"]["exit"] not in (0, 1):
                row["status"] = "check_failed"
        except Exception as exc:
            row["status"] = "check_failed"
            row["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
        emit(row)
    shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
