import csv
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
import v3_report as R

SRC = sys.argv[1]
OUT = f"{ROOT}/results/validation"
COHORT = "Untouched"
pulled = f"{SRC}/other/V3"
sections = [r["section"] for r in csv.DictReader(open(f"{HERE}/v6_section_info.tsv"), delimiter="\t")]
coh = {s: COHORT for s in sections}
elig = {r["section"] for r in csv.DictReader(open(f"{OUT}/V6_consensus.tsv"), delimiter="\t") if r["eligible"] == "yes"}
order = {s: i for i, s in enumerate(sections)}
asg = R.load(pulled, "out_v3/*_assignment.tsv", coh)
con = R.load(pulled, "out_v3/*_contrast.tsv", coh)
pla = R.load(pulled, "out_v3/*_placements.tsv", coh)
pla = pla[pla["section"].isin(elig)]
have3 = pla.groupby("section")["placement"].nunique()
pla = pla[pla["section"].isin(have3[have3 == 3].index)]
for df in (asg, con, pla):
    df["_o"] = df["section"].map(order)
asg.sort_values(["_o", "d_um"])[["section", "cohort", "d_um", "share_same_nucleus", "share_any_match", "median_nn_spacing_um", "n_cells"]].round(6).to_csv(f"{OUT}/V6_V3_assignment.tsv", sep="\t", index=False)
con.sort_values(["_o", "d_um"])[["section", "cohort", "d_um", "contrast", "contrast_relative_to_zero"]].round(6).to_csv(f"{OUT}/V6_V3_contrast.tsv", sep="\t", index=False)
pla.sort_values(["_o", "placement"])[["section", "cohort", "placement", "nuclear_contrast", "share_cells_matched_within_4um", "n_cells", "n_cells_in_windows"]].round(6).to_csv(f"{OUT}/V6_V3_placements.tsv", sep="\t", index=False)
rows = []
for endpoint in ("share_same_nucleus", "share_any_match"):
    for d, g in asg.groupby("d_um"):
        R.agg(rows, COHORT, endpoint, g[endpoint].to_numpy(), d_um=d)
for d, g in con.groupby("d_um"):
    R.agg(rows, COHORT, "contrast_relative_to_zero", g["contrast_relative_to_zero"].to_numpy(), d_um=d)
if len(pla):
    for name in ("nuclear_contrast", "share_cells_matched_within_4um"):
        w = pla.pivot(index="section", columns="placement", values=name)
        for pair in (("tissuetie", "explorer"), ("tissuetie", "histoalign"), ("histoalign", "explorer")):
            R.agg(rows, COHORT, f"{name}_{pair[0]}_minus_{pair[1]}", (w[pair[0]] - w[pair[1]]).to_numpy())
        for p in ("explorer", "tissuetie", "histoalign"):
            R.agg(rows, COHORT, f"{name}_{p}", w[p].to_numpy())
for label, endpoint, thr in R.THRESH:
    df = asg if endpoint == "share_same_nucleus" else con
    vals = []
    for sec, g in df.sort_values("d_um").groupby("section"):
        x = R.crossing(g["d_um"], g[endpoint], thr)
        vals.append(x)
        rows.append({"cohort": COHORT, "endpoint": label, "bin_um": "", "d_um": "", "section": sec, "median": "" if np.isnan(x) else x, "min": "", "max": "", "n_sections": 1})
    R.agg(rows, COHORT, label, vals)
pd.DataFrame(rows).round(6).to_csv(f"{OUT}/V6_V3_summary.tsv", sep="\t", index=False)
print(len(asg), len(con), len(pla))
