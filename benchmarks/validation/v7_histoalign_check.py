import argparse
import glob
import json
import math
import os
import shutil
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import v1_section as S
import v7_section as P

TT = "<work>"
CMP = TT + "/comparators"
V7 = TT + "/validation/V7"
SHIFTS = [0, 2, 5, 10, 30]


def explorer_csv(M, he_um, mol_um, path):
    G = np.linalg.inv(np.diag([1 / he_um, 1 / he_um, 1.0]) @ P.to3(M) @ np.diag([mol_um, mol_um, 1.0]))
    with open(path, "w", newline="") as f:
        f.write("\r\n".join(",".join(repr(float(v)) for v in row) for row in G))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--section", required=True)
    ap.add_argument("--sections", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows = [ln.rstrip("\n").split("\t") for ln in open(a.sections) if ln.strip()]
    sid, set_name, cohort = next(r for r in rows if r[0] == a.section)[:3]
    os.makedirs(a.out, exist_ok=True)
    path = f"{a.out}/{sid}.jsonl"
    done = {r["placement"] for r in map(json.loads, open(path))} if os.path.exists(path) else set()
    ha_dir = f"{CMP}/work/runs/{set_name}/histoalign/default/A/none/{sid}"
    tt_dir = f"{CMP}/work/runs/{set_name}/tissuetie/c936bc65f/A/none/{sid}"
    inp = json.load(open(ha_dir + "/inputs_run.json"))
    nat = inp["native"]
    he_um, mol_um = float(nat["he_native_um_per_px"]), float(nat["dapi_native_um_per_px"])
    Mv, csv_path = P.vendor_matrix(inp)
    tdoc = json.load(open(glob.glob(f"{tt_dir}/project/sections/*/layer/transform.json")[0]))
    Mt = P.to3(np.asarray(tdoc["matrix"], float).reshape(-1, 3)[:2])
    layer = np.load(tt_dir + "/layer_raw.npy")
    th = 2 * math.pi * S.h64(sid) / 2 ** 64
    work = f"{V7}/work_b2/{sid}"
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    shutil.copytree(ha_dir + "/ha_out/cache", work + "/cache")
    g = json.load(open(work + "/cache/global.json"))
    g["xenium"] = nat["xenium_dir"]
    g["dapi_path"] = nat["dapi_native"]
    json.dump(g, open(work + "/cache/global.json", "w"))
    placements = [("vendor", Mv, csv_path)]
    for d in SHIFTS:
        C = S.shift_matrix([d * math.cos(th), d * math.sin(th)])
        placements.append((f"tissuetie_A_shift{d}", C @ Mt, None))
    exe = os.path.join(os.path.dirname(sys.executable), "histoalign")
    for name, M, given in placements:
        if name in done:
            continue
        csvf = given or f"{work}/{name}.csv"
        if given is None:
            explorer_csv(M, he_um, mol_um, csvf)
        expect = P.apply(Mv, layer)
        p90, med = P.displacement(M, layer, expect)
        row = {"section": sid, "cohort": cohort, "placement": name, "displacement_from_vendor_p90_um": p90, "displacement_from_vendor_median_um": med,
               "shift_um": None if name == "vendor" else int(name.rsplit("shift", 1)[1]), "alignment_file": os.path.basename(csvf)}
        t0 = time.perf_counter()
        r = subprocess.run([exe, "qc", "--out", work, "--alignment", csvf, "--name", name, "--threads", "8"], capture_output=True, text=True)
        row["wall_s"] = round(time.perf_counter() - t0, 1)
        row["exit"] = r.returncode
        f = f"{work}/qc_ext_{name}.json"
        if r.returncode == 0 and os.path.exists(f):
            s = json.load(open(f))["summary"]
            row.update(status="ok", median_um=s.get("median_um"), p90_um=s.get("p90_um"), p99_um=s.get("p99_um"), n_tiles=s.get("n_tiles"), n_tiles_chance=s.get("n_tiles_chance"), n_matched=s.get("n_matched"), systematic_offset_um=s.get("systematic_offset_um"))
        else:
            row.update(status="failed", error=(r.stderr.strip().splitlines() or r.stdout.strip().splitlines() or [f"exit {r.returncode}"])[-1][:300])
        with open(path, "a") as fh:
            fh.write(json.dumps(row) + "\n")
    shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
