import argparse, glob, os
import pandas as pd
from cohort_labels import relabel

LEVEL_ORDER = ["none", "dropout", "spurious", "jitter", "thin", "opposing"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pulled", required=True)
    ap.add_argument("--t1", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    coh = {k: relabel(k, v) for k, v in pd.read_csv(a.t1, sep="\t").set_index("section_id")["cohort"].to_dict().items()}
    frames = [pd.read_csv(f, sep="\t") for f in sorted(glob.glob(f"{a.pulled}/out_v2/*_runs.tsv"))]
    runs = pd.concat(frames, ignore_index=True)
    runs.insert(1, "cohort", runs["section"].map(coh))
    for c in ("estimated_added_shift_um", "abs_error_um"):
        runs[c] = runs[c].round(5)
    runs["factor_level"] = runs["factor_level"].astype(str)
    runs["_o"] = runs["factor"].map(LEVEL_ORDER.index)
    runs = runs.sort_values(["cohort", "_o", "factor_level", "planted_shift_um", "section"]).drop(columns="_o")
    cols = ["section", "cohort", "factor", "factor_level", "planted_shift_um", "estimated_added_shift_um", "abs_error_um", "windows_scored", "windows_unreadable", "pass", "windows_error_over_1um"]
    runs[cols].to_csv(f"{a.out}/V2_runs.tsv", sep="\t", index=False)
    g = runs.groupby(["cohort", "factor", "factor_level", "planted_shift_um"], sort=False)
    rows = []
    for (cohort, factor, level, shift), d in g:
        rows.append({"cohort": cohort, "factor": factor, "factor_level": level, "planted_shift_um": shift, "sections": len(d),
                     "passed": int((d["pass"] == "pass").sum()), "failed": int((d["pass"] == "fail").sum()), "unreadable": int((d["pass"] == "unreadable").sum()),
                     "failed_sections": ";".join(d.loc[d["pass"] == "fail", "section"])})
    pd.DataFrame(rows).to_csv(f"{a.out}/V2_summary.tsv", sep="\t", index=False)


if __name__ == "__main__":
    main()
