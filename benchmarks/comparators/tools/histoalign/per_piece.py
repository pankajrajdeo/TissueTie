import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "common"))
import numpy as np
import geom as G
import score as S

MAX_UM = 100.0


def reference_points(inp):
    ref = inp["reference"]
    if ref["kind"] == "landmarks":
        return np.asarray(ref["layer_um"], float), np.asarray(ref["image_um"], float)
    z = np.load(ref["points_npz"])
    return z["layer_um"], z["image_um"]


def apply(M, pts):
    pts = np.asarray(pts, float)
    return pts @ M[:2, :2].T + M[:2, 2]


def assign(xy_px, cores, px_um):
    names = list(cores)
    lo = np.array([[cores[k][0], cores[k][1]] for k in names])
    hi = np.array([[cores[k][2], cores[k][3]] for k in names])
    out = np.full(len(xy_px), "", dtype=object)
    for i, p in enumerate(xy_px):
        d = np.maximum(np.maximum(lo - p, p - hi), 0.0)
        dist = np.hypot(d[:, 0], d[:, 1])
        j = int(np.argmin(dist))
        if dist[j] * px_um <= MAX_UM:
            out[i] = names[j]
    return out


def score_run(run):
    inp = json.load(open(f"{run}/inputs_run.json"))
    ha = f"{run}/ha_out"
    g = json.load(open(f"{ha}/cache/global.json"))
    per = json.load(open(f"{ha}/per_piece_transforms.json"))
    layer0, exp0 = reference_points(inp)
    P = G.Planted(inp["planted_he"], inp["image_extent_um"], seed=0)
    off, (cw, ch) = G.he_canvas(P, inp["image_extent_um"])
    newp = P.forward(exp0) - off
    keep = P.keep(exp0) & (newp[:, 0] >= 0) & (newp[:, 0] < cw) & (newp[:, 1] >= 0) & (newp[:, 1] < ch)
    layer, expect = layer0[keep], newp[keep]
    pts = np.load(f"{run}/points.npy")
    assert len(pts) == len(layer) and np.allclose(pts, layer), "stored points differ from the recomputed layer points"
    nat = inp["native"]
    he_um, mol_um = nat["he_native_um_per_px"], nat["dapi_native_um_per_px"]
    Gg = np.loadtxt(f"{ha}/he_to_xenium_global_alignment.csv", delimiter=",")
    Gg = np.vstack([Gg, [0, 0, 1]]) if Gg.shape == (2, 3) else Gg
    xy = pts / mol_um
    he_global = apply(np.linalg.inv(Gg), xy)
    cores = {p["id"]: p["core_dapi0"] for p in g["pieces"] if p.get("kind") == "block" and "core_dapi0" in p}
    reg = assign(xy, cores, g["xenium_px_um"])
    he_piece = he_global.copy()
    used = 0
    for pid, d in per.items():
        s = reg == pid
        if s.any():
            he_piece[s] = apply(np.linalg.inv(np.array(d["he0_to_xenium_px"])), xy[s])
            used += int(s.sum())
    eg = S.landmark_error(he_global * he_um, expect)
    ep = S.landmark_error(he_piece * he_um, expect)
    stored = json.load(open(f"{run}/result.json"))
    return {"section": inp["id"], "planted": inp["planted_he"], "n_points": eg["n"], "global_median_um": eg["median_um"], "global_p90_um": eg["p90_um"],
            "per_piece_median_um": ep["median_um"], "per_piece_p90_um": ep["p90_um"], "per_piece_within_3um": int((np.array(ep["per_point_um"]) <= 3.0).sum()),
            "global_within_3um": int((np.array(eg["per_point_um"]) <= 3.0).sum()), "points_with_a_piece": used, "pieces": len(per),
            "stored_global_median_um": stored.get("median_um"), "stored_global_status": stored.get("status")}


if __name__ == "__main__":
    out = sys.argv[1]
    rows = []
    for run in sys.argv[2:]:
        r = score_run(run)
        r["run"] = run.split("/runs/")[-1]
        rows.append(r)
        print(json.dumps({k: r[k] for k in ("run", "global_median_um", "stored_global_median_um", "per_piece_median_um", "per_piece_p90_um", "points_with_a_piece", "n_points")}), flush=True)
    json.dump(rows, open(out, "w"), indent=1)
