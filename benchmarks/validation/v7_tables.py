import csv
import glob
import json
import os
import sys

import numpy as np
import pandas as pd
from scipy.stats import beta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SRC = sys.argv[1]
OUT = f"{ROOT}/results/validation"
NUC, TIS, NEAR = 3.0, 28.0, 5.0
VERIFIED = ("nucleus_verified", "tissue_verified")
DISPLAY = {"tissuetie": "TissueTie", "histoalign": "histoalign", "histology_align": "histology_align", "valis": "VALIS", "wsireg": "wsireg", "palom": "palom", "pharaoh": "PHARAOH",
           "accredit": "ACCREDIT", "cv_sift": "SIFT + RANSAC (OpenCV)", "elastix": "elastix", "explorer": "10x Explorer matrix"}
ORDER = ["10x Explorer matrix", "histoalign", "histology_align", "ACCREDIT", "palom", "SIFT + RANSAC (OpenCV)", "PHARAOH", "VALIS", "wsireg", "elastix", "TissueTie"]
CROSS_COLUMNS = ["cohort_group", "cohort", "section", "tool", "tool_id", "setting", "start", "row_type", "status", "reason", "displacement_um", "displacement_basis", "recomputed_displacement_um",
                 "recomputed_agrees", "displacement_class", "near_limit_3_to_5_um", "tier", "tier_in_process", "tier_agrees", "reported_residual_um", "printed_statistic_um", "covered_share", "passed_share_nucleus",
                 "passed_share_tissue", "reasons", "exit_code", "check_wall_s", "matrix_source", "affine_fit_max_um", "stored_final_p90_um", "stored_global_affine_p90_um"]


def tsv(path):
    return list(csv.DictReader(open(path), delimiter="\t"))


def write(name, cols, rows):
    with open(f"{OUT}/{name}", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter="\t", extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def rnd(v, k=4):
    return "" if v is None or (isinstance(v, float) and np.isnan(v)) else (round(v, k) if isinstance(v, float) else v)


def klass(d):
    if d is None:
        return ""
    return "within_3um" if d <= NUC else ("beyond_28um" if d > TIS else "from_3_to_28um")


def load_cells():
    rows = []
    for p in sorted(glob.glob(f"{SRC}/out_untouched/*.jsonl") + glob.glob(f"{SRC}/out_development/*.jsonl")):
        rows += [json.loads(ln) for ln in open(p)]
    return rows


v6 = {(r["tool_id"], r["start"], r["section"]): r for r in tsv(f"{ROOT}/results/validation/V6_sections_runs.tsv")}


def cross_rows(cells):
    out = []
    for r in cells:
        tid = r["tool_id"]
        group = "Untouched" if r["cohort"] == "Untouched" else "Development"
        row = {"cohort_group": group, "cohort": r["cohort"], "section": r["section"], "tool": DISPLAY[tid], "tool_id": tid, "setting": r.get("setting", ""), "start": r["start"],
               "row_type": "vendor" if tid == "explorer" else ("reference_not_counted" if tid == "tissuetie" else "counted"), "status": r["status"], "reason": r.get("reason") or r.get("error") or "",
               "matrix_source": r.get("matrix_source", ""), "affine_fit_max_um": rnd(r.get("affine_fit_max_um"), 8),
               "stored_final_p90_um": rnd(r.get("stored_p90_um")), "stored_global_affine_p90_um": rnd(r.get("stored_aux_p90_um"))}
        if r["status"] == "check_failed" and "layer_raw.npy" in (r.get("error") or ""):
            row["status"] = "not_stored"
            row["reason"] = "the stored run has no layer_raw.npy, so the placement cannot be read the same way (matrix_um is stored but its sampled points and the start-B base are not)"
        if r["status"] == "reference_not_checked":
            row["status"] = "reference"
            v = v6.get((tid, r["start"], r["section"]))
            row["tier"] = v["tier"] if v else ""
        d = None
        if tid == "explorer":
            d = 0.0
            row["displacement_basis"] = "the vendor placement itself"
        elif r["status"] in ("ok", "reference_not_checked", "not_expressible") and r.get("stored_p90_um") is not None:
            if "mapped_aux" in (r.get("matrix_source") or ""):
                d, row["displacement_basis"] = r.get("stored_aux_p90_um"), "stored 90th percentile of the global affine stage"
            else:
                d, row["displacement_basis"] = r["stored_p90_um"], "stored 90th percentile of the final mapping"
        if d is not None:
            row["displacement_um"] = rnd(d)
            row["displacement_class"] = klass(d)
            row["near_limit_3_to_5_um"] = "yes" if NUC < d <= NEAR else "no"
        if r.get("recomputed_p90_um") is not None and d is not None and tid != "explorer":
            row["recomputed_displacement_um"] = rnd(r["recomputed_p90_um"])
            row["recomputed_agrees"] = "yes" if abs(r["recomputed_p90_um"] - d) <= 0.05 else "no"
        if "cli" in r:
            c, i = r["cli"], r.get("inproc", {})
            row.update(tier=c.get("tier") or "", exit_code=c.get("exit"), check_wall_s=c.get("wall_s"), printed_statistic_um=rnd(c.get("statistic")))
            row.update(tier_in_process=i.get("tier", ""), reported_residual_um=rnd(i.get("residual_um")), covered_share=rnd(i.get("covered_share")), passed_share_nucleus=rnd(i.get("passed_nucleus")),
                       passed_share_tissue=rnd(i.get("passed_tissue")), reasons=" | ".join(x for x in [i.get("reason") or "", *(i.get("notes") or [])] if x) or i.get("error", ""))
            row["tier_agrees"] = "yes" if i.get("tier") == c.get("tier") else "no"
            if not c.get("tier"):
                row["reason"] = row["reason"] or (c.get("stderr") or "")
        out.append(row)
    return out


def ci(k, n):
    if n == 0:
        return "", ""
    lo = 0.0 if k == 0 else beta.ppf(0.025, k, n - k + 1)
    hi = 1.0 if k == n else beta.ppf(0.975, k + 1, n - k)
    return round(float(lo), 4), round(float(hi), 4)


def one_sided_upper(k, n):
    return "" if n == 0 else round(float(1.0 if k == n else beta.ppf(0.95, k + 1, n - k)), 4)


def outcome_rows(df, group, scope, start, note=""):
    c = df[df.status == "ok"]
    rows = []

    def add(outcome, num, den, bound="two_sided"):
        lo, hi = ci(num, den)
        rows.append({"part": "A", "cohort_group": group, "scope": scope, "start": start, "outcome": outcome, "numerator": num, "denominator": den, "proportion": rnd(num / den) if den else "",
                     "exact_ci95_low": lo, "exact_ci95_high": hi, "exact_one_sided_upper95": one_sided_upper(num, den) if bound == "upper" else "", "note": note})

    b28 = c[c.displacement_class == "beyond_28um"]
    b5 = c[c.displacement_um.astype(float) > NEAR]
    w3 = c[c.displacement_class == "within_3um"]
    mid = c[(c.displacement_um.astype(float) > NUC) & (c.displacement_um.astype(float) <= NEAR)]
    add("beyond 28 um that receive any tier (Nucleus-verified or Tissue-verified)", int(b28.tier.isin(VERIFIED).sum()), len(b28), "upper")
    add("beyond 28 um that receive Nucleus-verified", int((b28.tier == "nucleus_verified").sum()), len(b28), "upper")
    add("beyond 5 um that receive Nucleus-verified", int((b5.tier == "nucleus_verified").sum()), len(b5), "upper")
    add("beyond 5 um that receive any tier", int(b5.tier.isin(VERIFIED).sum()), len(b5), "upper")
    add("within 3 um that receive Nucleus-verified (yield)", int((w3.tier == "nucleus_verified").sum()), len(w3))
    add("within 3 um that receive any tier", int(w3.tier.isin(VERIFIED).sum()), len(w3))
    add("from 3 to 5 um (near the limit) that receive Nucleus-verified", int((mid.tier == "nucleus_verified").sum()), len(mid))
    rows.append({"part": "A", "cohort_group": group, "scope": scope, "start": start, "outcome": "cells by displacement class (within 3 / 3 to 28 / beyond 28 um) among checked", "numerator": f"{len(w3)} / {int((c.displacement_class == 'from_3_to_28um').sum())} / {len(b28)}",
                 "denominator": len(c), "note": note})
    other = df[df.status != "ok"].status.value_counts().to_dict()
    for s in ("failed", "not_applicable", "not_run", "not_expressible", "not_stored", "check_failed"):
        rows.append({"part": "A", "cohort_group": group, "scope": scope, "start": start, "outcome": f"cells {s} (not in any denominator)", "numerator": int(other.get(s, 0)), "denominator": len(df), "note": note})
    return rows


def part_a(cross):
    counted = cross[cross.row_type.isin(["counted", "vendor"])]
    rows = []
    for group in ("Untouched", "Development"):
        g = counted[counted.cohort_group == group]
        if not len(g):
            continue
        for tool in ORDER:
            t = g[g.tool == tool]
            if not len(t):
                continue
            starts = ["-"] if tool == "10x Explorer matrix" else ["A", "B", "A and B"]
            for s in starts:
                sub = t if s in ("-", "A and B") else t[t.start == s]
                rows += outcome_rows(sub, group, tool, s)
        pooled = g[g.row_type == "counted"]
        for s in ("A", "B", "A and B"):
            sub = pooled if s == "A and B" else pooled[pooled.start == s]
            rows += outcome_rows(sub, group, "all nine tools pooled", s, "secondary: cells are not independent (one section appears under every tool and both starts)")
    return rows


def gate_table(cross, cells):
    mapping = tsv(f"{HERE}/v7_gate_mapping.tsv")
    mp = {(m["tool"], m["label_as_stored"]): m for m in mapping}
    raw = {(r["section"], r["tool_id"], r["start"]): r for r in cells}
    rows = []
    for _, c in cross[cross.row_type == "counted"].iterrows():
        r = raw[(c.section, c.tool_id, c.start)]
        tool, label, shown = c.tool, None, ""
        if c.tool_id == "histology_align":
            label, shown = (r.get("gate_label"), r.get("gate_detail"))
        elif c.tool_id == "accredit":
            q = r.get("gate_label")
            shown = "" if q is None else f"QCS {q}"
            label = None if q is None else ("QCS at or above 0.65 (good registration)" if q >= 0.65 else ("QCS from 0.45 to below 0.65 (acceptable but imperfect)" if q >= 0.45 else "QCS below 0.45 (poor) or below 0.25 (failed)"))
        elif c.tool_id == "histoalign":
            lab = r.get("gate_label")
            label, shown = (None if lab is None else ("no flag" if lab == "no flag" else "flagged")), f"{lab}; {r.get('gate_detail')}"
        elif c.tool_id == "pharaoh":
            label = "Stage 8 accepted/promoted flag, holdout medians, pair counts (pharaoh.log tail)" if c.status != "failed" else "tool refused or failed (no homography written)"
            shown = r.get("gate_detail") or ""
        elif c.tool_id == "valis":
            label = "registration error summary of the registrar"
        else:
            label = "none"
        if c.status in ("not_applicable", "not_run", "not_stored"):
            verdict, secondary, source = c.status, c.status, ""
        elif c.status == "failed" and c.tool_id != "pharaoh":
            verdict, secondary, source = "no_placement", "no_placement", ""
        elif label is None:
            verdict, secondary, source = "no_verdict", "no_verdict", "stored label missing"
        else:
            m = mp[(tool, label)]
            verdict, secondary, source = m["accepted"], m["secondary_accepted"], m["source"]
        rows.append({"cohort_group": c.cohort_group, "cohort": c.cohort, "section": c.section, "tool": tool, "start": c.start, "status": c.status, "gate_label_as_stored": label or "", "gate_values": shown,
                     "verdict": verdict, "verdict_secondary": secondary, "displacement_um": c.displacement_um, "displacement_class": c.displacement_class, "near_limit_3_to_5_um": c.near_limit_3_to_5_um,
                     "check_tier": c.tier})
    return pd.DataFrame(rows)


def part_b(gates):
    rows = []
    for group in ("Untouched", "Development"):
        g = gates[gates.cohort_group == group]
        if not len(g):
            continue
        for tool in ORDER:
            t = g[g.tool == tool]
            if not len(t) or tool in ("10x Explorer matrix", "TissueTie"):
                continue
            for s in ("A", "B", "A and B"):
                sub = t if s == "A and B" else t[t.start == s]
                for which, col in (("primary", "verdict"), ("secondary", "verdict_secondary")):
                    if which == "secondary" and tool != "ACCREDIT":
                        continue
                    judged = sub[sub[col].isin(["accepted", "not_accepted"]) & (sub.displacement_um != "")]
                    acc = judged[judged[col] == "accepted"]
                    d = acc.displacement_um.astype(float)

                    def add(outcome, num, den, bound=False):
                        lo, hi = ci(num, den)
                        rows.append({"part": "B", "cohort_group": group, "scope": tool + ("" if which == "primary" else " (secondary reading)"), "start": s, "outcome": outcome, "numerator": num, "denominator": den,
                                     "proportion": rnd(num / den) if den else "", "exact_ci95_low": lo, "exact_ci95_high": hi, "exact_one_sided_upper95": one_sided_upper(num, den) if bound else "", "note": ""})

                    add("accepted by the tool's own gate, of cells with a verdict", len(acc), len(judged))
                    add("accepted and beyond 5 um from the vendor placement, of accepted", int((d > NEAR).sum()), len(acc), True)
                    add("accepted and beyond 28 um from the vendor placement, of accepted", int((d > TIS).sum()), len(acc), True)
                    add("the same accepted-and-beyond-5 um cells given Nucleus-verified by `tissuetie check`", int(((d > NEAR).to_numpy() & (acc.check_tier == "nucleus_verified").to_numpy()).sum()), int((d > NEAR).sum()))
                    add("the same accepted-and-beyond-28 um cells given any tier by `tissuetie check`", int(((d > TIS).to_numpy() & acc.check_tier.isin(VERIFIED).to_numpy()).sum()), int((d > TIS).sum()))
                    add("`tissuetie check` Nucleus-verified among the cells with a verdict that the gate did not accept, within 3 um", int(((judged[col] == "not_accepted") & (judged.displacement_class == "within_3um") & (judged.check_tier == "nucleus_verified")).sum()),
                        int(((judged[col] == "not_accepted") & (judged.displacement_class == "within_3um")).sum()))
                    rest = sub[~sub.index.isin(judged.index)].verdict.value_counts().to_dict()
                    for k in ("no_verdict", "not_stored", "no_placement", "not_applicable", "not_run"):
                        if which == "primary":
                            rows.append({"part": "B", "cohort_group": group, "scope": tool, "start": s, "outcome": f"cells with verdict {k} (no tier from the tool's own gate)", "numerator": int(rest.get(k, 0)), "denominator": len(sub), "note": ""})
    return rows


def b2_table():
    rows = []
    for p in sorted(glob.glob(f"{SRC}/out_b2/*.jsonl")):
        rows += [json.loads(ln) for ln in open(p)]
    out = []
    for r in rows:
        flag = ""
        if r["status"] == "ok":
            chance = (r.get("n_tiles_chance") or 0) / r["n_tiles"] if r.get("n_tiles") else None
            flags = []
            if r["median_um"] > 1.0:
                flags.append("median above 1 um")
            if chance is not None and chance > 0.05:
                flags.append("more than 5 percent of squares at chance")
            flag = "; ".join(flags) if flags else "no flag"
        out.append({"cohort": r["cohort"], "section": r["section"], "placement": r["placement"], "shift_um": r.get("shift_um") if r.get("shift_um") is not None else "", "displacement_from_vendor_p90_um": rnd(r["displacement_from_vendor_p90_um"]),
                    "status": r["status"], "median_um": rnd(r.get("median_um")), "p90_um": rnd(r.get("p90_um")), "p99_um": rnd(r.get("p99_um")), "squares": r.get("n_tiles"), "squares_at_chance": r.get("n_tiles_chance"),
                    "nucleus_pairs": r.get("n_matched"), "documented_flag": flag, "wall_s": r.get("wall_s"), "error": r.get("error", "")})
    return pd.DataFrame(out)


def b2_summary(b2):
    rows = []
    for place in ["vendor", "tissuetie_A_shift0", "tissuetie_A_shift2", "tissuetie_A_shift5", "tissuetie_A_shift10", "tissuetie_A_shift30"]:
        t = b2[b2.placement == place]
        ok = t[t.status == "ok"]
        flagged = int((ok.documented_flag != "no flag").sum())
        lo, hi = ci(flagged, len(ok))
        rows.append({"part": "B2", "cohort_group": "Untouched", "scope": "histoalign qc on " + place, "start": "A", "outcome": "flagged by the documented slide flag (median above 1 um or more than 5 percent of squares at chance), of sections measured",
                     "numerator": flagged, "denominator": len(ok), "proportion": rnd(flagged / len(ok)) if len(ok) else "", "exact_ci95_low": lo, "exact_ci95_high": hi,
                     "note": f"median of the reported medians {rnd(float(ok.median_um.astype(float).median()))} um (range {rnd(float(ok.median_um.astype(float).min()))} to {rnd(float(ok.median_um.astype(float).max()))}); failed {int((t.status != 'ok').sum())}" if len(ok) else "no measured section"})
    return rows


def v6_consistency(cross):
    u = cross[(cross.cohort_group == "Untouched") & (cross.status.isin(["ok", "reference"])) & (cross.stored_final_p90_um != "")]
    agree = sum(1 for _, r in u.iterrows() if abs(float(r.stored_final_p90_um) - float(v6[(r.tool_id, r.start, r.section)]["p90_um"])) <= 1e-4)
    return [{"part": "check", "cohort_group": "Untouched", "scope": "all cells with a stored placement", "start": "A and B", "outcome": "stored 90th percentile read from the run folders equals V6_sections_runs.tsv (to 1e-4 um)", "numerator": agree, "denominator": len(u),
             "proportion": rnd(agree / len(u)) if len(u) else "", "note": ""},
            {"part": "check", "cohort_group": "all", "scope": "checked cells", "start": "A and B", "outcome": "displacement recomputed from the matrix equals the stored value (within 0.05 um)", "numerator": int((cross.recomputed_agrees == "yes").sum()),
             "denominator": int(cross.recomputed_agrees.isin(["yes", "no"]).sum()), "note": ""},
            {"part": "check", "cohort_group": "all", "scope": "checked cells", "start": "A and B", "outcome": "tier of the command equals the tier of the in-process measurement", "numerator": int((cross.tier_agrees == "yes").sum()),
             "denominator": int(cross.tier_agrees.isin(["yes", "no"]).sum()), "note": ""}]


def main():
    cells = load_cells()
    cross = pd.DataFrame(cross_rows(cells))
    cross["tool"] = pd.Categorical(cross["tool"], ORDER)
    cross = cross.sort_values(["cohort_group", "section", "tool", "start"]).reset_index(drop=True)
    cross["tool"] = cross["tool"].astype(str)
    cross = cross.fillna("")
    write("V7_cross_check.tsv", CROSS_COLUMNS, cross.to_dict("records"))
    gates = gate_table(cross, cells)
    write("V7_own_gates.tsv", list(gates.columns), gates.to_dict("records"))
    b2 = b2_table()
    if len(b2):
        write("V7_histoalign_check.tsv", list(b2.columns), b2.to_dict("records"))
    summary = part_a(cross) + part_b(gates) + (b2_summary(b2) if len(b2) else []) + v6_consistency(cross)
    cols = ["part", "cohort_group", "scope", "start", "outcome", "numerator", "denominator", "proportion", "exact_ci95_low", "exact_ci95_high", "exact_one_sided_upper95", "note"]
    write("V7_summary.tsv", cols, summary)
    c = cross[cross.row_type != "reference_not_counted"]
    print(len(cross), "cross rows", len(gates), "gate rows", len(b2), "b2 rows", len(summary), "summary rows")
    print(c.groupby(["cohort_group", "status"]).size())
    chk = cross[cross.recomputed_agrees == "no"]
    print("recomputed displacement disagrees in", len(chk), "cells")
    print("tier disagreement cli vs in-process:", int((cross.tier_agrees == "no").sum()))


if __name__ == "__main__":
    main()
