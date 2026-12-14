import glob, json, os, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import sections as S
import windows as Wn
import nucstats as N


def score_sample(ds, s, frame_shift_um=(0.0, 0.0)):
    wd = S.workdir(ds, s)
    win = Wn.select(ds, s)
    base = win["base_um_per_px"]
    M = Wn.adopted_matrix(ds, s)
    X = C.apply(M, np.load(wd + "/nuclei_um.npy").astype(np.float64)) * base + np.asarray(frame_shift_um)
    rows = []
    for f in sorted(glob.glob(wd + "/det/*.npz")):
        name = os.path.basename(f)[:-4]
        z = np.load(f)
        meta = json.load(open(f[:-4] + ".json"))
        stats = []
        for k, w in enumerate(win["windows"]):
            D = z["xy_um"][z["win"] == k]
            region = (w["x0"] * base, w["y0"] * base, (w["x0"] + w["size_px"]) * base, (w["y0"] + w["size_px"]) * base)
            stats.append(N.window_stats(X, D, region))
        agg = N.aggregate(stats)
        if agg is None:
            continue
        agg.update({"dataset": ds, "section": s, "detector": name, "tier_from_unseen": C.tier_from(agg), "seconds_per_window": meta["seconds_per_window_median"], "peak_gpu_mb": meta.get("peak_torch_gpu_mb")})
        rows.append(agg)
    return rows


if __name__ == "__main__":
    out = sys.argv[1]
    rows = []
    only = os.environ.get("TT_ONLY")
    for ds, s in S.tasks():
        if ds == "GSE250346" and (not only or s in only.split(",")):
            rows += score_sample(ds, s)
    cols = ["dataset", "section", "detector", "n_windows", "n_points", "n_det", "density_ratio_det_over_x", "det_precision_8um", "median_nn_um", "null_median_nn_um", "matched_share_8um", "null_matched_share_8um", "excess_8um",
            "p50_matched_8um", "p90_matched_8um", "share_matched_within_3um", "share_matched_within_5um", "mutual_share_of_x", "mutual_p50_um", "mutual_p90_um", "mutual_p50_after_square_offset_um", "mutual_p90_after_square_offset_um",
            "ha_n_squares", "ha_median_offset_um", "ha_median_raw_offset_um", "ha_share_chance_squares", "matched_share_28um", "null_matched_share_28um", "excess_28um", "tier_from_unseen", "seconds_per_window", "peak_gpu_mb"]
    with open(out, "w") as f:
        f.write("\t".join(cols) + "\n")
        for r in rows:
            f.write("\t".join("" if r.get(c) is None else ("%.4g" % r[c] if isinstance(r[c], float) else str(r[c])) for c in cols) + "\n")
    print("rows", len(rows))
