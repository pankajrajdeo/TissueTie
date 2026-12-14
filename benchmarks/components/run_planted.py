import json, os, sys, time, traceback
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import sections as S
import pairs as PR
import matchers as MT

RANSAC_PX = 4.0
MIN_INLIERS = 30


def ransac(pa, pb, thr_px):
    if len(pa) < 6:
        return None, 0, None
    M, inl = cv2.estimateAffinePartial2D(pa.astype(np.float32), pb.astype(np.float32), method=cv2.RANSAC, ransacReprojThreshold=thr_px, maxIters=20000, confidence=0.9999)
    if M is None:
        return None, 0, None
    return C.to3(M), int(inl.sum()), inl.ravel().astype(bool)


def estimate_points(spec, a, b, work_um):
    h, w = a.shape[:2]
    cand = []
    for o in spec.orients:
        ak = np.ascontiguousarray(C.DIHEDRAL_IMG[o](a))
        pa, pb = spec.fn(ak, b)
        M, n, _ = ransac(np.asarray(pa) + 0.5, np.asarray(pb) + 0.5, RANSAC_PX)
        s = np.sqrt(abs(np.linalg.det(M[:2, :2]))) if M is not None else 0
        if M is not None and not (0.8 < s < 1.25):
            n = 0
        cand.append((n, o, M, len(pa)))
    cand.sort(key=lambda c: -c[0])
    best = cand[0]
    if best[2] is None or best[0] < 6:
        return None, best[0], 1.0, best[1], best[3]
    D = C.DIHEDRAL[best[1]](w, h)
    S_px = best[2] @ D
    sc = np.diag([work_um, work_um, 1.0])
    second = cand[1][0] if len(cand) > 1 else 0
    return sc @ S_px @ np.linalg.inv(sc), best[0], (second / best[0] if best[0] else 1.0), best[1], best[3]


def estimate_direct(spec, a, b, work_um):
    M, score, amb = MT.fft_orient(a, b, work_um)
    n = 0
    if spec.direct == "fft_sift":
        M, n = MT.refine_sift(a, b, work_um, M)
    return M, n, amb, "fft", int(round(score * 1000))


def run_matcher(name, tasks, out):
    spec = MT.SPECS[name]
    rows = []
    done = set()
    if os.path.exists(out):
        for l in open(out):
            r = json.loads(l)
            done.add((r["dataset"], r["section"], r["planted"]))
    f = open(out, "a")
    try:
        import torch
        has_cuda = torch.cuda.is_available()
    except Exception:
        has_cuda = False
    for ds, s in tasks:
        pair = PR.load_pair(ds, s, spec.work_um)
        a, b, w, ext, T = pair["a"], pair["b"], pair["work_um"], pair["extent_a_um"], pair["truth"]
        for pn, P in C.planted_set(ext).items():
            if (ds, s, pn) in done:
                continue
            ap = C.warp_image(a, P, w) if pn != "none" else a
            t0 = time.time()
            row = {"dataset": ds, "section": s, "matcher": name, "planted": pn, "work_um": w, "ship": spec.ship}
            try:
                if has_cuda:
                    torch.cuda.reset_peak_memory_stats()
                if spec.direct:
                    M, n, amb, orient, nm = estimate_direct(spec, ap, b, w)
                else:
                    M, n, amb, orient, nm = estimate_points(spec, ap, b, w)
                row.update({"inliers": n, "ambiguity": amb, "orientation": orient, "n_matches": nm, "seconds": time.time() - t0})
                if has_cuda:
                    row["peak_gpu_mb"] = torch.cuda.max_memory_allocated() / 2 ** 20
                if M is None:
                    row.update({"status": "no_estimate", "err_centre_um": None, "err_corner_um": None, "err_max_um": None})
                else:
                    ec, ek, em = C.frame_error(M, P, T, ext)
                    row.update({"status": "ok", "err_centre_um": ec, "err_corner_um": ek, "err_max_um": em})
            except Exception as e:
                row.update({"status": "error", "error": repr(e)[:300], "seconds": time.time() - t0})
                traceback.print_exc()
            f.write(json.dumps(row) + "\n")
            f.flush()
            print(name, ds, s, pn, row.get("status"), row.get("err_max_um"), row.get("inliers"), round(row["seconds"], 2), flush=True)


if __name__ == "__main__":
    name = sys.argv[1]
    sel = sys.argv[2].split(",") if len(sys.argv) > 2 else None
    tasks = [t for t in S.tasks() if not sel or t[0] in sel]
    secs = os.environ.get("TT_SECTIONS")
    if secs:
        tasks = [t for t in tasks if t[1] in secs.split(",")]
    d = S.WORK + "/" + os.environ.get("TT_PLANTED_DIR", "planted")
    os.makedirs(d, exist_ok=True)
    run_matcher(name, tasks, "%s/%s.jsonl" % (d, name))
