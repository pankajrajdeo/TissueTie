import glob, json, os, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import sections as S
import nucstats as N
import refine as R

COLS = ["dataset", "section", "detector", "frame", "n_windows", "n_points", "median_nn_um", "null_median_nn_um", "matched_share_8um", "null_matched_share_8um", "excess_8um", "p90_matched_8um", "mutual_share_of_x",
        "mutual_p50_um", "mutual_p90_um", "mutual_p90_after_square_offset_um", "ha_n_squares", "ha_median_offset_um", "ha_median_raw_offset_um", "ha_share_chance_squares", "excess_28um", "tier_from_unseen"]


def fmt(v):
    return "" if v is None else ("%.4g" % v if isinstance(v, float) else str(v))


def histoalign_frame(smp, variant="histoalign"):
    p = "%s/%s/he_to_xenium_global_alignment_um.csv" % (smp.wd, variant)
    if not os.path.exists(p):
        return None
    M = np.loadtxt(p, delimiter=",")
    return np.diag([smp.base, smp.base, 1.0]) @ np.linalg.inv(C.to3(M))


def pharaoh_frame(smp):
    p = smp.wd + "/pharaoh_out/dapi_to_he_homography_level0.json"
    if not os.path.exists(p):
        return None
    H = np.array(C.load_json(p)["homography_3x3"], float)
    inp = C.load_json(smp.wd + "/pharaoh_in/inputs.json")
    u, hu = inp["dapi_um"], inp["he_um"]
    A = np.array([[1 / u, 0, -0.5], [0, 1 / u, -0.5], [0, 0, 1]])
    B = np.array([[hu, 0, 0.5 * hu], [0, hu, 0.5 * hu], [0, 0, 1]])
    return B @ H @ A


def frames(smp, shifts):
    out = {"adopted": smp.T0}
    ph = pharaoh_frame(smp)
    if ph is not None:
        out["pharaoh"] = ph
    for v in ("histoalign", "histoalign_no_refinement"):
        h = histoalign_frame(smp, v)
        if h is not None:
            out[v] = h
    for sh in shifts:
        T = smp.T0.copy()
        T[:2, 2] += np.array([sh, sh]) * 0.70710678
        out["adopted_shift_%gum" % sh] = T
    return out


def main(out):
    rows = []
    shifts = [5, 25, 100, 1000]
    dets = os.environ.get("TT_DETS", "adaptive_peak,instanseg_brightfield").split(",")
    only = os.environ.get("TT_ONLY")
    for ds, s in S.tasks():
        if ds != "GSE250346" or (only and s not in only.split(",")):
            continue
        smp = R.Sample(ds, s)
        for d in dets:
            if not os.path.exists("%s/det/%s.npz" % (smp.wd, d)):
                continue
            for fname, T in frames(smp, shifts).items():
                stats = smp.stats(T, d, range(len(smp.regions)))
                agg = N.aggregate(stats)
                if agg is None:
                    continue
                agg.update({"dataset": ds, "section": s, "detector": d, "frame": fname, "tier_from_unseen": C.tier_from(agg)})
                rows.append(agg)
        print(s, len(rows), flush=True)
    with open(out, "w") as f:
        f.write("\t".join(COLS) + "\n")
        for r in rows:
            f.write("\t".join(fmt(r.get(c)) for c in COLS) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
