import glob, json, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import summarize_planted as SP

DENSE = ("dinov2_b", "dinov2_vitb14", "hoptimus0")


def num(df, cols):
    for c in cols:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def read_tsv(p):
    d = pd.read_csv(p, sep="\t", dtype=str)
    return d[d["dataset"] != "dataset"]


def detectors(raw, out):
    d = read_tsv(raw + "/detectors.tsv")
    d = num(d, [c for c in d.columns if c not in ("dataset", "section", "detector", "tier_from_unseen")])
    d.to_csv(out + "/detectors_by_section.tsv", sep="\t", index=False, float_format="%.4g")
    keys = ["det_precision_8um", "density_ratio_det_over_x", "median_nn_um", "p50_matched_8um", "p90_matched_8um", "share_matched_within_3um", "excess_8um", "mutual_p50_um", "mutual_p90_um", "mutual_p90_after_square_offset_um", "ha_median_offset_um", "seconds_per_window", "peak_gpu_mb"]
    g = d.groupby("detector")
    s = g[keys].median()
    s.insert(0, "n_sections", g.size())
    s["sections_approximate_or_better"] = d[d.tier_from_unseen != "pending"].groupby("detector").size()
    s["sections_aligned"] = d[d.tier_from_unseen == "aligned"].groupby("detector").size()
    s = s.fillna({"sections_aligned": 0})
    s.round(4).to_csv(out + "/detectors.tsv", sep="\t", float_format="%.4g")
    base = d[d.detector == "otsu_h"].set_index("section")
    rows = []
    for det, x in d.groupby("detector"):
        x = x.set_index("section")
        j = x.index.intersection(base.index)
        for k in ("p50_matched_8um", "excess_8um", "mutual_p90_um", "share_matched_within_3um"):
            diff = x.loc[j, k] - base.loc[j, k]
            rows.append({"detector": det, "metric": k, "n_sections": len(j), "median_diff_vs_otsu_h": diff.median(), "sections_better": int((diff < 0).sum() if k != "excess_8um" and k != "share_matched_within_3um" else (diff > 0).sum()), "sections_worse": int((diff > 0).sum() if k != "excess_8um" and k != "share_matched_within_3um" else (diff < 0).sum())})
    pd.DataFrame(rows).to_csv(out + "/detectors_paired_vs_otsu_h.tsv", sep="\t", index=False, float_format="%.4g")


def matchers(raw, out):
    df = SP.load(raw + "/planted")
    df["set"] = df["dataset"]
    dense = df[df.matcher.isin(DENSE)]
    main = df[~df.matcher.isin(DENSE)]
    SP.summarize(main, ["matcher", "set"]).to_csv(out + "/matchers_by_set.tsv", sep="\t", index=False, float_format="%.4g")
    SP.summarize(main, ["matcher", "planted"]).to_csv(out + "/matchers_by_transform.tsv", sep="\t", index=False, float_format="%.4g")
    SP.summarize(main, ["matcher"]).to_csv(out + "/matchers_overall.tsv", sep="\t", index=False, float_format="%.4g")
    main.to_csv(out + "/matchers_rows.tsv", sep="\t", index=False, float_format="%.5g")
    if len(dense):
        SP.summarize(dense, ["matcher", "set"]).to_csv(out + "/dense_features_by_set.tsv", sep="\t", index=False, float_format="%.4g")
        SP.summarize(dense, ["matcher"]).to_csv(out + "/dense_features.tsv", sep="\t", index=False, float_format="%.4g")
    p = main.pivot_table(index=["dataset", "section", "planted"], columns="matcher", values="err_max_um")
    rows = []
    for base in ("sift_coarse",):
        for m in p.columns:
            if m == base:
                continue
            q = p[[m, base]].dropna()
            d = q[m] - q[base]
            sec = q.reset_index().assign(d=d.values).groupby(["dataset", "section"]).d.median()
            rows.append({"matcher": m, "baseline": base, "n_pairs": len(q), "median_err_diff_um": d.median(), "pairs_better_by_1um": int((d < -1).sum()), "pairs_worse_by_1um": int((d > 1).sum()), "pairs_within_1um": int((d.abs() <= 1).sum()), "sections": len(sec), "sections_median_better": int((sec < 0).sum()), "sections_median_worse": int((sec > 0).sum())})
    pd.DataFrame(rows).to_csv(out + "/matchers_paired_vs_sift_coarse.tsv", sep="\t", index=False, float_format="%.4g")


def null(raw, out):
    rows = []
    for f in sorted(glob.glob(raw + "/null/*.jsonl")):
        d = pd.read_json(f, lines=True)
        if not len(d):
            continue
        for ds, g in d.groupby("dataset"):
            r = {"matcher": g.matcher.iloc[0], "set": ds, "pairs": len(g), "valid": int(g["valid"].fillna(False).sum()), "max_inliers": float(g["inliers"].max()), "median_inliers": float(g["inliers"].median())}
            if "tier_if_accepted" in g:
                r["tier_aligned_or_approximate_if_accepted"] = int(g[g["valid"] == True].tier_if_accepted.isin(["aligned", "approximate"]).sum())
            rows.append(r)
    pd.DataFrame(rows).to_csv(out + "/null.tsv", sep="\t", index=False, float_format="%.4g")


def frames(raw, out):
    f = read_tsv(raw + "/frames.tsv")
    f = num(f, [c for c in f.columns if c not in ("dataset", "section", "detector", "frame", "tier_from_unseen")])
    f.to_csv(out + "/frames_by_section.tsv", sep="\t", index=False, float_format="%.4g")
    keys = ["median_nn_um", "p90_matched_8um", "mutual_p50_um", "mutual_p90_um", "excess_8um", "ha_median_offset_um"]
    s = f.groupby(["detector", "frame"])[keys].median()
    t = f.groupby(["detector", "frame"]).tier_from_unseen.value_counts().unstack(fill_value=0)
    s = s.join(t)
    s.round(4).to_csv(out + "/frames.tsv", sep="\t", float_format="%.4g")
    ls = [read_tsv(x) for x in sorted(glob.glob(raw + "/ladder/*.tsv"))]
    if ls:
        l = pd.concat(ls).drop_duplicates(["section", "detector", "start_shift_um", "step"], keep="last")
        l = num(l, [c for c in l.columns if c not in ("dataset", "section", "detector", "step", "tier_from_unseen")])
        l.to_csv(out + "/ladder_by_section.tsv", sep="\t", index=False, float_format="%.4g")
        order = ["start", "translation_det", "translation_profile", "affine", "warp"]
        k2 = ["median_nn_um", "p90_matched_8um", "mutual_p50_um", "mutual_p90_um", "excess_8um", "ha_median_offset_um"]
        s2 = l.groupby(["detector", "start_shift_um", "step"], sort=False)[k2].median()
        t2 = l.groupby(["detector", "start_shift_um", "step"], sort=False).tier_from_unseen.value_counts().unstack(fill_value=0)
        s2.join(t2).round(4).to_csv(out + "/ladder.tsv", sep="\t", float_format="%.4g")


def main(raw, out):
    os.makedirs(out, exist_ok=True)
    for fn in (detectors, matchers, null, frames):
        try:
            fn(raw, out)
        except FileNotFoundError as e:
            print("skip", fn.__name__, e)
    ag = raw + "/frame_agreement.tsv"
    if os.path.exists(ag):
        open(out + "/histoalign_vs_adopted.tsv", "w").write(open(ag).read())


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
