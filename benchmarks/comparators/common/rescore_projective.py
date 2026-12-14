import glob, json, os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import geom as G
import score as S
import runner as R

WORK = R.WORK


def main():
    out = sys.argv[1]
    rows, planted_hits = [], 0
    for f in sorted(glob.glob(f"{WORK}/runs/*/*/*/*/*/*/result.json")):
        r = json.load(open(f))
        M = r.get("matrix_um")
        if r.get("status") != "ok" or M is None:
            continue
        M = np.asarray(M, float)
        dev = float(np.abs(M[2] - [0, 0, 1]).max()) if M.shape == (3, 3) else 0.0
        if dev < 1e-9:
            continue
        d = os.path.dirname(f)
        if r.get("planted_side", "layer") != "layer":
            planted_hits += 1
            continue
        pts = np.load(d + "/points.npy")
        inp = json.load(open(d + "/inputs_run.json"))
        inp["layer_extent_um"] = inp.get("orig_layer_extent_um", inp["layer_extent_um"])
        start, planted = r.get("start", "A"), r.get("planted", "none")
        chain, layer0, exp0, _ = R.build_chain(inp, planted, start)
        keep = np.ones(len(layer0), bool) if (start == "A" and planted == "none") else chain.keep(layer0)
        exp = exp0[keep]
        if len(exp) != len(pts):
            planted_hits += 1
            continue
        mapped = G.apply(M, pts)
        e = S.landmark_error(mapped, exp)
        affine = pts @ M[:2, :2].T + M[:2, 2]
        e0 = S.landmark_error(affine, exp)
        far = np.hypot(*(mapped - affine).T)
        rows.append({"run": d[len(WORK) + 6:], "planted": planted, "start": start, "tool": r["tool"], "section": r["section"], "third_row": M[2].tolist(), "median_affine_only_um": e0["median_um"], "p90_affine_only_um": e0["p90_um"],
                     "median_full_um": e["median_um"], "p90_full_um": e["p90_um"], "max_homography_term_um": float(far.max()), "stored_median_um": r.get("median_um"), "stored_p90_um": r.get("p90_um")})
    json.dump({"rows": rows, "not_rescored": planted_hits}, open(out, "w"), indent=1)
    for x in rows:
        print(json.dumps(x))
    print("projective-row runs not rescored (he-side planting or length mismatch):", planted_hits)


if __name__ == "__main__":
    main()
