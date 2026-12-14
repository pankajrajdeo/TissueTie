import argparse, glob
import numpy as np
import pandas as pd
from cohort_labels import relabel

THRESH = (("retention_below_0.9_d_um", "share_same_nucleus", 0.9), ("retention_below_0.5_d_um", "share_same_nucleus", 0.5), ("contrast_below_0.5_d_um", "contrast_relative_to_zero", 0.5))


def crossing(d, v, t):
    d, v = np.asarray(d, float), np.asarray(v, float)
    for i in range(1, len(d)):
        if v[i] < t:
            if v[i - 1] >= t:
                return float(d[i - 1] + (v[i - 1] - t) / (v[i - 1] - v[i]) * (d[i] - d[i - 1]))
            return float(d[i])
    return float("nan")


def load(pulled, pattern, coh, key="section"):
    df = pd.concat([pd.read_csv(f, sep="\t") for f in sorted(glob.glob(f"{pulled}/{pattern}"))], ignore_index=True)
    df.insert(1, "cohort", df[key].map(coh))
    return df


def agg(rows, cohort, endpoint, vals, bin_um="", d_um=""):
    v = np.asarray(vals, float)
    v = v[~np.isnan(v)]
    rows.append({"cohort": cohort, "endpoint": endpoint, "bin_um": bin_um, "d_um": d_um, "section": "all", "median": float(np.median(v)) if len(v) else "", "min": float(v.min()) if len(v) else "", "max": float(v.max()) if len(v) else "", "n_sections": int(len(v))})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pulled", required=True)
    ap.add_argument("--t1", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    t1 = pd.read_csv(a.t1, sep="\t")
    coh = {s_: relabel(s_, c) for s_, c in t1.set_index("section_id")["cohort"].items()}
    elig = set(t1.loc[t1["eligible"] == "yes", "section_id"])
    asg = load(a.pulled, "out_v3/*_assignment.tsv", coh)
    con = load(a.pulled, "out_v3/*_contrast.tsv", coh)
    pla = load(a.pulled, "out_v3/*_placements.tsv", coh)
    bins = load(a.pulled, "out_bins/*_bins.tsv", coh)
    pla = pla[pla["section"].isin(elig)]
    sections_with_all = pla.groupby("section")["placement"].nunique()
    pla = pla[pla["section"].isin(sections_with_all[sections_with_all == 3].index)]
    cohort_order = {"Development-seen": 0, "Seen before freeze": 1, "Held-back (Visium HD)": 1, "Development pair": 2}
    cohort_groups = {"Development-seen": ["Development-seen"], "Seen before freeze": ["Seen before freeze", "Held-back (Visium HD)"], "Development pair": ["Development pair"]}
    for df in (asg, con, pla, bins):
        df["_o"] = df["cohort"].map(cohort_order)
    out = a.out
    asg.sort_values(["_o", "section", "d_um"])[["section", "cohort", "d_um", "share_same_nucleus", "share_any_match", "median_nn_spacing_um", "n_cells"]].round(6).to_csv(f"{out}/V3_assignment.tsv", sep="\t", index=False)
    con.sort_values(["_o", "section", "d_um"])[["section", "cohort", "d_um", "contrast", "contrast_relative_to_zero"]].round(6).to_csv(f"{out}/V3_contrast.tsv", sep="\t", index=False)
    pla.sort_values(["_o", "section", "placement"])[["section", "cohort", "placement", "nuclear_contrast", "share_cells_matched_within_4um", "n_cells", "n_cells_in_windows"]].round(6).to_csv(f"{out}/V3_placements.tsv", sep="\t", index=False)
    bins.sort_values(["_o", "section", "bin_um", "d_um"])[["section", "cohort", "bin_um", "d_um", "spearman", "n_bins"]].round(6).to_csv(f"{out}/V3_bins.tsv", sep="\t", index=False)

    rows = []
    for cohort, members in cohort_groups.items():
        for endpoint, df in (("share_same_nucleus", asg), ("share_any_match", asg)):
            for d, g in df[df["cohort"].isin(members)].groupby("d_um"):
                agg(rows, cohort, endpoint, g[endpoint].to_numpy(), d_um=d)
        for d, g in con[con["cohort"].isin(members)].groupby("d_um"):
            agg(rows, cohort, "contrast_relative_to_zero", g["contrast_relative_to_zero"].to_numpy(), d_um=d)
        for (b, d), g in bins[bins["cohort"].isin(members)].groupby(["bin_um", "d_um"]):
            agg(rows, g["cohort"].iloc[0], "spearman_counts_vs_hematoxylin", g["spearman"].to_numpy(), bin_um=b, d_um=d)
        for name, key in (("nuclear_contrast", "nuclear_contrast"), ("share_cells_matched_within_4um", "share_cells_matched_within_4um")):
            w = pla[pla["cohort"].isin(members)].pivot(index="section", columns="placement", values=key)
            for pair in (("tissuetie", "explorer"), ("tissuetie", "histoalign"), ("histoalign", "explorer")):
                agg(rows, cohort, f"{name}_{pair[0]}_minus_{pair[1]}", (w[pair[0]] - w[pair[1]]).to_numpy())
            for p in ("explorer", "tissuetie", "histoalign"):
                agg(rows, cohort, f"{name}_{p}", w[p].to_numpy())
        for label, endpoint, thr in THRESH:
            df = asg if endpoint == "share_same_nucleus" else con
            vals = []
            for sec, g in df[df["cohort"].isin(members)].sort_values("d_um").groupby("section"):
                x = crossing(g["d_um"], g[endpoint], thr)
                vals.append(x)
                rows.append({"cohort": cohort, "endpoint": label, "bin_um": "", "d_um": "", "section": sec, "median": "" if np.isnan(x) else x, "min": "", "max": "", "n_sections": 1})
            agg(rows, cohort, label, vals)
    summary = pd.DataFrame(rows).round(6)
    summary.to_csv(f"{out}/V3_summary.tsv", sep="\t", index=False)


if __name__ == "__main__":
    main()
