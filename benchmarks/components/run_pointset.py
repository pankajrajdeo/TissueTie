import json, os, sys, time, traceback
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import sections as S
import pairs as PR
import pointset as PS


def run(det, tasks, out):
    done = set()
    if os.path.exists(out):
        for l in open(out):
            r = json.loads(l)
            done.add((r["dataset"], r["section"], r["planted"]))
    f = open(out, "a")
    for ds, s in tasks:
        wd = S.workdir(ds, s)
        if not os.path.exists("%s/ws_%s.npy" % (wd, det)):
            continue
        D = np.load("%s/ws_%s.npy" % (wd, det)).astype(np.float64)
        slide = S.slide_of(ds, s)
        base, (W, H) = C.pyramid_meta(ds, slide)
        ext_b = (W * base, H * base)
        X = np.load(wd + ("/nuclei_um.npy" if ds == "GSE250346" else "/cells_um.npy")).astype(np.float64)
        prep = C.load_json(wd + "/prep.json")
        ext_a = (prep["dapi_shape_hw"][1] * prep["dapi_um_per_px"], prep["dapi_shape_hw"][0] * prep["dapi_um_per_px"])
        T = PR.load_truth(ds, s)
        for pn, P in C.planted_set(ext_a).items():
            if (ds, s, pn) in done:
                continue
            row = {"dataset": ds, "section": s, "matcher": "pointset_" + det, "planted": pn, "ship": "classical"}
            t0 = time.time()
            try:
                A = C.apply(P, X)
                M, info = PS.register(A, D, ext_a, ext_b)
                ec, ek, em = C.frame_error(M, P, T, ext_a)
                row.update({"status": "ok", "err_centre_um": ec, "err_corner_um": ek, "err_max_um": em, "inliers": int(info["tiles"][-1][1]) if info["tiles"] else 0,
                            "ambiguity": info["ambiguity"], "coarse_score": info["coarse_score"], "seconds": time.time() - t0})
            except Exception as e:
                traceback.print_exc()
                row.update({"status": "error", "error": repr(e)[:300], "seconds": time.time() - t0})
            f.write(json.dumps(row) + "\n")
            f.flush()
            print(row["matcher"], ds, s, pn, row.get("status"), row.get("err_max_um"), row.get("inliers"), flush=True)


if __name__ == "__main__":
    det = sys.argv[1]
    sel = sys.argv[2].split(",")
    tasks = [t for t in S.tasks() if t[0] in sel]
    os.makedirs(S.WORK + "/planted", exist_ok=True)
    run(det, tasks, "%s/planted/pointset_%s.jsonl" % (S.WORK, det))
