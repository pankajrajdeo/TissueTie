import csv
import os
import statistics
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, f"{ROOT}/benchmarks/comparators/common")
import tier_floors as TF
from order_statistics import median_interval

OUT = f"{ROOT}/results/validation"


def tsv(name):
    p = f"{OUT}/{name}"
    return list(csv.DictReader(open(p), delimiter="\t")) if os.path.exists(p) else []


def f(x):
    return float(x) if x not in ("", None) else None


rows = []
COLS = ["outcome", "scope", "start", "item", "numerator", "denominator", "value", "lower", "upper", "note"]


def add(outcome, scope, start, item, num="", den="", value="", lower="", upper="", note=""):
    rows.append({"outcome": outcome, "scope": scope, "start": start, "item": item, "numerator": num, "denominator": den, "value": value, "lower": lower, "upper": upper, "note": note})


def mrange(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return "", "", ""
    return round(statistics.median(vals), 4), round(min(vals), 4), round(max(vals), 4)


tiers = tsv("V6_tiers.tsv")
for start in ("A", "B"):
    for tier, limit in (("nucleus_verified", 3.0), ("tissue_verified", 28.0)):
        cert = [r for r in tiers if r["start"] == start and r["tier"] == tier]
        ass = [r for r in cert if r["classification"] != "certified-no-assessable-score"]
        con = [r for r in ass if r["classification"] == "certified-and-contradicted"]
        na = [r for r in cert if r["classification"] == "certified-no-assessable-score"]
        ub = TF.upper_bound(len(con), len(ass)) if ass else None
        add(1, f"certified {tier}, Consensus p90 above {limit:g} um", start, "contradicted over certified with an assessable score", len(con), len(ass),
            round(len(con) / len(ass), 4) if ass else "", 0 if ass else "", round(ub, 4) if ub is not None else "",
            f"certified {len(cert)}; contradicted: {', '.join(r['section'] for r in con) or 'none'}; one-sided exact 95 percent upper bound on the contradiction rate")
        add(1, f"certified {tier}, no assessable Consensus score", start, "certified sections without an assessable score", len(na), len(cert), "", "", "",
            "; ".join(f"{r['section']} ({r['reason_not_assessable']})" for r in na) or "none")

cons = tsv("V6_consensus.tsv")
for start in ("A", "B"):
    for ref in ("histoalign", "10x matrix"):
        for sn in ("all windows", "outside the fit pool (select + report)"):
            sel = [r for r in cons if r["tissuetie_start"] == start and r["reference"] == ref and r["window_set"] == sn and r["eligible"] == "yes" and int(r["paired_windows"] or 0) >= 15]
            vals = [f(r["median_difference_um"]) for r in sel]
            m, lo, hi = mrange(vals)
            add(2, f"paired median difference TissueTie minus {ref}, {sn}", start, "eligible sections with at least 15 paired windows", len(sel),
                sum(1 for r in cons if r["tissuetie_start"] == start and r["reference"] == ref and r["window_set"] == sn and r["eligible"] == "yes"), m, lo, hi,
                f"median of per-section medians (um) with range; lower by more than 0.5 um in {sum(1 for v in vals if v < -0.5)}, higher in {sum(1 for v in vals if v > 0.5)}")

runs = tsv("V6_sections_runs.tsv")
by = defaultdict(list)
for r in runs:
    by[(r["tool"], r["setting"], r["start"])].append(r)
for (tool, setting, start), g in by.items():
    st = Counter(r["status"] for r in g)
    ok = [r for r in g if r["status"] == "ok"]
    m, lo, hi = mrange([f(r["p90_um"]) for r in ok])
    add(3, f"{tool} {setting}, sections within 5 um of the vendor matrix (p90)", start, f"ok {st['ok']}, failed {st['failed']}, not applicable {st['not applicable']}, not run {st['not run']}",
        sum(1 for r in ok if r["within_5um"] == "1"), len(g), m, lo, hi, "value, lower, upper are the median, minimum and maximum p90 over finished runs (um)")

pl = tsv("V6_planted.tsv")
by = defaultdict(list)
for r in pl:
    by[(r["tool"], r["transform"])].append(r)
for (tool, tr), g in by.items():
    st = Counter(r["status"] for r in g)
    ok = [r for r in g if r["status"] == "ok"]
    m, lo, hi = mrange([f(r["scored_median_um"]) for r in ok])
    tiers_c = Counter(r["tier"] for r in ok) if tool == "TissueTie" else None
    add(4, f"{tool}, planted {tr}, run within 3 um", "A", f"ok {st['ok']}, failed {st['failed']}, not applicable {st['not applicable']}, not run {st['not run']}",
        sum(1 for r in ok if r["within_3um"] == "1"), len(g), m, lo, hi,
        "median, minimum and maximum of the per-section median error (um)" + (f"; tiers {dict(tiers_c)}" if tiers_c else ""))

tt = [r for r in pl if r["tool"] == "TissueTie" and r["status"] == "ok"]
p90 = {id(r): f(r["p90_um"]) for r in tt}
over = [r for r in tt if p90[id(r)] > 3]
m, lo, hi = mrange([p90[id(r)] for r in tt])
add(4, "TissueTie, all planted runs, 90th-percentile error against the planted transform within 3 um", "A", f"ok {len(tt)}; the per-run median is within 3 um in {sum(1 for r in tt if r['within_3um'] == '1')} of {len(tt)}",
    sum(1 for r in tt if p90[id(r)] <= 3), len(tt), m, lo, hi, "value, lower, upper are the median, minimum and maximum of the per-run 90th percentile (um)")
for tier, label in (("nucleus_verified", "nucleus_verified"), ("tissue_verified", "tissue_verified")):
    g = [r for r in tt if r["tier"] == tier]
    og = [r for r in g if p90[id(r)] > 3]
    named = "; ".join(f"{r['section']} {r['transform']} {p90[id(r)]:.2f} um" for r in og)
    add(4, f"TissueTie, {label} planted runs with the 90th-percentile error above 3 um", "A", "runs above 3 um over runs with this tier", len(og), len(g), "", mrange([p90[id(r)] for r in og])[1], mrange([p90[id(r)] for r in og])[2],
        f"lower and upper are the minimum and maximum of those p90 (um); {named or 'none'}; the global fit cannot follow a non-rigid 25 um warp and the tier reads the report windows only")
dev = [r for r in tsv("../comparators/final/936bc65f/final_936bc65f_planted_sections.tsv") if r["tool"] == "tissuetie" and r["status"] == "ok" and r["tier"] == "nucleus_verified"]
add(4, "TissueTie, development sections, nucleus_verified planted runs with the 90th-percentile error above 3 um", "A", "runs above 3 um over nucleus_verified runs", sum(1 for r in dev if f(r["p90_um"]) > 3), len(dev), "", "", "",
    "from the planted-sections table of the final run (frozen wheel), 100 finished TissueTie runs")

for r in tsv("V6_V1_decisions.tsv"):
    add(5, f"V1 {r['corruption']} level {r['level']}", "A (stored base placement)", "accepted outside the 3 um tolerance over accepted; accepted outside over outside",
        r["nucleus_tol_3um_accepted_outside"], r["n_sections"], r["nucleus_tol_3um_accepted_outside_over_accepted"], r["nucleus_tol_3um_accepted_outside_over_accepted_ci95"], r["nucleus_tol_3um_accepted_outside_over_outside"],
        f"accepted nucleus {r['accepted_nucleus']}, tissue only {r['accepted_tissue_only']}, pending {r['pending']}, not ok {r['n_not_ok']}; value is outside/accepted, lower is its 95 percent interval, upper is outside/outside; 28 um: accepted outside over accepted {r['tissue_tol_28um_accepted_outside_over_accepted']}")

for r in tsv("V6_V3_summary.tsv"):
    if r["section"] == "all" and r["endpoint"].startswith(("nuclear_contrast", "share_cells_matched")):
        add(6, r["endpoint"], "A", "eligible sections with all three placements", "", r["n_sections"], r["median"], r["min"], r["max"], "median, minimum, maximum over sections")
pl3 = tsv("V6_V3_placements.tsv")
w = defaultdict(dict)
for r in pl3:
    w[r["section"]][r["placement"]] = f(r["nuclear_contrast"])
for a, b in (("tissuetie", "explorer"), ("tissuetie", "histoalign"), ("histoalign", "explorer")):
    d = [v[a] - v[b] for v in w.values() if a in v and b in v]
    add(6, f"nuclear contrast {a} minus {b}", "A", "sections where the first is higher", sum(1 for x in d if x > 0), len(d), "", "", "", "sections are the unit")

for start in ("A", "B"):
    for ref in ("histoalign", "10x matrix"):
        for sn in ("all windows", "outside the fit pool (select + report)"):
            vals = [f(r["median_difference_um"]) for r in cons if r["tissuetie_start"] == start and r["reference"] == ref and r["window_set"] == sn and r["eligible"] == "yes" and int(r["paired_windows"] or 0) >= 15]
            iv = median_interval(vals)
            if iv is None:
                continue
            add(2, f"paired median difference TissueTie minus {ref}, {sn}, distribution-free interval for the median over sections", start, "eligible sections with at least 15 paired windows", len(vals), len(vals),
                round(statistics.median(vals), 4), round(iv["lower"], 4), round(iv["upper"], 4),
                f"order statistics {iv['lower_rank']} and {iv['upper_rank']} of {iv['n']}; achieved coverage {iv['coverage']:.4f} (at least 0.95)")

with open(f"{OUT}/V6_summary.tsv", "w", newline="") as fh:
    wr = csv.DictWriter(fh, fieldnames=COLS, delimiter="\t", lineterminator="\n")
    wr.writeheader()
    wr.writerows(rows)
print(len(rows))
