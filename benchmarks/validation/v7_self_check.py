import argparse
import json
import os
import shutil
import subprocess
import sys
import time

TT = "<work>"
CMP = TT + "/comparators"
V7 = TT + "/validation/V7"
KEYS = ["median_um", "p90_um", "p99_um", "n_tiles", "n_tiles_chance", "n_matched", "systematic_offset_um"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--section", required=True)
    ap.add_argument("--sections", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows = [ln.rstrip("\n").split("\t") for ln in open(a.sections) if ln.strip()]
    sid, set_name, cohort = next(r for r in rows if r[0] == a.section)[:3]
    os.makedirs(a.out, exist_ok=True)
    ha_dir = f"{CMP}/work/runs/{set_name}/histoalign/default/A/none/{sid}"
    nat = json.load(open(ha_dir + "/inputs_run.json"))["native"]
    stored = json.load(open(ha_dir + "/ha_out/qc_final.json"))["summary"]
    work = f"{V7}/work_b2_self/{sid}"
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    shutil.copytree(ha_dir + "/ha_out/cache", work + "/cache")
    g = json.load(open(work + "/cache/global.json"))
    g["xenium"] = nat["xenium_dir"]
    g["dapi_path"] = nat["dapi_native"]
    json.dump(g, open(work + "/cache/global.json", "w"))
    exe = os.path.join(os.path.dirname(sys.executable), "histoalign")
    t0 = time.perf_counter()
    r = subprocess.run([exe, "qc", "--out", work, "--alignment", ha_dir + "/ha_out/he_to_xenium_global_alignment.csv", "--name", "self", "--threads", "8"], capture_output=True, text=True)
    row = {"section": sid, "cohort": cohort, "wall_s": round(time.perf_counter() - t0, 1), "exit": r.returncode}
    f = f"{work}/qc_ext_self.json"
    if r.returncode == 0 and os.path.exists(f):
        s = json.load(open(f))["summary"]
        row["status"] = "ok"
        for k in KEYS:
            row["stored_" + k], row["supplied_" + k] = stored.get(k), s.get(k)
    else:
        row.update(status="failed", error=(r.stderr.strip().splitlines() or r.stdout.strip().splitlines() or [f"exit {r.returncode}"])[-1][:300])
    json.dump(row, open(f"{a.out}/{sid}.json", "w"))
    shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
