import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, f"{ROOT}/benchmarks/manuscript")
sys.path.insert(0, HERE)
import display as D
from v3_report import crossing

VAL = f"{ROOT}/results/validation"
FINAL = f"{ROOT}/results/comparators/final/936bc65f/final_936bc65f_sections.tsv"
SOURCES = f"{ROOT}/benchmarks/DATA_SOURCES.tsv"
WHEEL = "c936bc65f"
RELEASE_PAIRS = {"breast_rep2": "breast_rep1"}
COLUMNS = ["summary", "cohort", "start", "quantity", "bin_um", "d_um", "section_unit_value", "section_unit_n", "patient_unit_value", "patient_unit_n", "merged_sections"]


def groups():
    d = pd.read_csv(SOURCES, sep="\t").set_index("section_id")["shared_patient_group"].str.replace(r" \(inferred\)", "", regex=True)
    return {s: g for s, g in d.items() if g.startswith("CRC_P")}


PATIENT = groups()


def units(sections):
    out = {}
    for s in sections:
        key = RELEASE_PAIRS.get(s) or PATIENT.get(s) or s
        out.setdefault(key, []).append(s)
    return out


def summarise(values):
    sections = list(values)
    un = units(sections)
    vs = np.array([values[s] for s in sections], float)
    ok = ~np.isnan(vs)
    sec_n = int(ok.sum())
    sec_v = float(np.median(vs[ok])) if sec_n else np.nan
    pu = []
    for members in un.values():
        m = np.array([values[s] for s in members], float)
        m = m[~np.isnan(m)]
        if len(m):
            pu.append(float(m.mean()))
    merged = ";".join("+".join(m) for m in un.values() if len(m) > 1)
    return sec_v, sec_n, (float(np.median(pu)) if pu else np.nan), len(pu), merged


def add(rows, summary, cohort, start, quantity, values, bin_um="", d_um=""):
    sv, sn, pv, pn, merged = summarise(values)
    rows.append({"summary": summary, "cohort": cohort, "start": start, "quantity": quantity, "bin_um": bin_um, "d_um": d_um,
                 "section_unit_value": round(sv, 6) if sn else "", "section_unit_n": sn, "patient_unit_value": round(pv, 6) if pn else "", "patient_unit_n": pn, "merged_sections": merged})


def main():
    rows = []
    sec = pd.read_csv(FINAL, sep="\t")
    sec = sec[sec.wheel == WHEEL].copy()
    sec["cohort_name"] = sec.section.map(D.cohort_name)
    for start in ("A", "B"):
        for coh in ("Development-seen", "Seen before freeze"):
            g = sec[(sec.start == start) & (sec.cohort_name == coh)]
            for col, ref in (("median_diff_vs_histoalign_um", "histoalign"), ("median_diff_vs_shipped_um", "10x Explorer matrix")):
                vals = {r.section: (float(r[col]) if pd.notna(r[col]) else np.nan) for _, r in g.iterrows()}
                add(rows, "paired median difference, TissueTie minus reference (median of per-section medians, um)", coh, "A as shipped" if start == "A" else "B pre-oriented", f"minus {ref}", vals)
    asg = pd.read_csv(f"{VAL}/V3_assignment.tsv", sep="\t")
    con = pd.read_csv(f"{VAL}/V3_contrast.tsv", sep="\t")
    coh = "Development-seen"
    for name, df, col in (("share of cells keeping the same nucleus", asg, "share_same_nucleus"), ("nuclear contrast relative to zero displacement", con, "contrast_relative_to_zero")):
        x = df[df.cohort == coh]
        for d, g in x.groupby("d_um"):
            add(rows, "V3 translation endpoints (median over units)", coh, "A", name, dict(zip(g.section, g[col])), d_um=d)
    for label, df, col, thr in (("retention below 0.9 (um)", asg, "share_same_nucleus", 0.9), ("retention below 0.5 (um)", asg, "share_same_nucleus", 0.5), ("contrast below 0.5 (um)", con, "contrast_relative_to_zero", 0.5)):
        x = df[df.cohort == coh].sort_values("d_um")
        vals = {s: crossing(g["d_um"], g[col], thr) for s, g in x.groupby("section")}
        add(rows, "V3 translation endpoints (median over units)", coh, "A", label, vals)
    bins = pd.read_csv(f"{VAL}/V3_bins.tsv", sep="\t")
    x = bins[bins.cohort == "Held-back (Visium HD)"]
    for (b, d), g in x.groupby(["bin_um", "d_um"]):
        add(rows, "V3 bin correlation, Spearman of counts and haematoxylin (median over units)", "Held-back (Visium HD)", "vendor frame", "spearman", dict(zip(g.section, g.spearman)), bin_um=b, d_um=d)
    pd.DataFrame(rows, columns=COLUMNS).to_csv(f"{VAL}/S2_patient_unit.tsv", sep="\t", index=False, lineterminator="\n")
    print(len(rows))


if __name__ == "__main__":
    main()
