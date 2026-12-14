import json, os, shutil, subprocess, sys, time
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sections as S
import prep_xenium as P

KEEP = ("he_to_xenium_global_alignment.csv", "he_to_xenium_global_alignment_um.csv", "qc_final.json", "REPORT.md", "per_region_alignment_qc.csv", "per_piece_transforms.json")


VARIANTS = {"histoalign": [], "histoalign_no_refinement": ["--max-shift-um", "0.001"]}


def run(ds, s):
    assert ds == "GSE250346" and s in S.GSE250346_TRAIN
    todo = [v for v in VARIANTS if not os.path.exists("%s/%s/he_to_xenium_global_alignment_um.csv" % (S.workdir(ds, s), v))]
    if not todo:
        print("exists", s)
        return
    scratch = S.TT + "/tmp/ha_%s" % s
    t0 = time.time()
    try:
        got = P.extract(P.find_tar(ds, s), scratch)
        nb = pd.read_csv(got["nucleus_boundaries.csv.gz"], usecols=["cell_id", "vertex_x", "vertex_y"])
        nb.to_parquet(scratch + "/nucleus_boundaries.parquet")
        os.remove(got["nucleus_boundaries.csv.gz"])
        he = "%s/%s/pyramids/%s.tif" % (S.W, ds, s)
        for v in todo:
            out = "%s/%s" % (S.workdir(ds, s), v)
            work = scratch + "/out_" + v
            cmd = ["histoalign", "register", "--xenium", scratch, "--he", he, "--he-mpp", "0.5", "--out", work, "--threads", "1"] + VARIANTS[v]
            t1 = time.time()
            r = subprocess.run(cmd, capture_output=True, text=True)
            os.makedirs(out, exist_ok=True)
            open(out + "/stdout.txt", "w").write(r.stdout[-6000:] + "\n" + r.stderr[-3000:])
            for k in KEEP:
                if os.path.exists(os.path.join(work, k)):
                    shutil.copy(os.path.join(work, k), out)
            json.dump({"cmd": " ".join(cmd), "returncode": r.returncode, "seconds": time.time() - t1}, open(out + "/run.json", "w"))
            print(s, v, "rc", r.returncode, round(time.time() - t1), flush=True)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
