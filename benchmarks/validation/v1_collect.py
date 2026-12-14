import csv
import glob
import json
import os
import sys
from collections import defaultdict

from scipy.stats import beta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
RAW = f"{ROOT}/results/validation/raw"
OUT = f"{ROOT}/results/validation"
sys.path.insert(0, HERE)
from cohort_labels import relabel

NUCLEUS_TOL, TISSUE_TOL = 3.0, 28.0
WORD = {"nucleus_verified": "Nucleus-verified", "tissue_verified": "Tissue-verified", "pending": "Pending"}
COHORTS = ["Development-seen", "Seen before freeze", "Development pair"]
STAT_NAME = "p90 of the per-window offset lengths on the report windows"
ROUTINE_NOTE = "the record was fitted by TissueTie: only the windows it was not fitted or selected on were read"
CORRUPTIONS = ["translation", "rotation", "scale", "local_block", "crop", "sparse", "unrelated"]
SWEEP_KINDS = ("translation", "rotation", "scale")
NUC_LIMITS = [1, 1.5, 2, 2.5, 3, 4, 5, 7.5, 10]
TIS_LIMITS = [10, 20, 28, 40, 60]


def read_tsv(path):
    return list(csv.DictReader(open(path), delimiter="\t"))


def load(pattern):
    return [json.loads(line) for path in sorted(glob.glob(pattern)) for line in open(path)]


def cp(k, n):
    if n == 0:
        return "", ""
    lo = 0.0 if k == 0 else beta.ppf(0.025, k, n - k + 1)
    hi = 1.0 if k == n else beta.ppf(0.975, k + 1, n - k)
    return f"{lo:.4f}", f"{hi:.4f}"


def num(v, digits=4):
    return "" if v is None else (f"{v:.{digits}f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v))


def truth(row):
    added = row.get("planted_added_p90_um")
    if added is not None:
        a = round(float(added), 6)
        return a > NUCLEUS_TOL, a > TISSUE_TOL
    if row.get("outside_by_design"):
        return True, True
    return None, None


def variants():
    import v1_section as S
    return S.variants("")


def build_runs(sections, cohort_of, eligible_of):
    main = {(r["section"], r["corruption"], r["level"]): r for r in load(f"{RAW}/*_main.jsonl")}
    rows = []
    for sec in sections:
        for kind, level in variants():
            r = main.get((sec, kind, level))
            base = {"section": sec, "cohort": cohort_of[sec], "eligible_for_independent_score": eligible_of[sec], "corruption": kind, "level": level}
            if r is None:
                rows.append({**base, "status": "not_run", "status_reason": "no result was recorded for this run"})
                continue
            cli, inp, con = r.get("cli") or {}, r.get("inproc") or {}, r.get("consensus") or {}
            out_nuc, out_tis = truth(r)
            reasons = []
            if inp.get("reason"):
                reasons.append(inp["reason"])
            reasons += [n for n in cli.get("notes", []) if n != ROUTINE_NOTE and not n.startswith("Next:")]
            row = {**base, "planted_added_p90_um": num(r.get("planted_added_p90_um")), "tier": WORD.get(cli.get("tier"), cli.get("tier") or ""),
                   "tier_statistic_um": num(cli.get("statistic")), "tier_statistic_name": STAT_NAME, "covered_share": num(inp.get("covered_share")),
                   "reasons": " | ".join(reasons), "consensus_residual_um": num(con.get("p90")), "consensus_windows": num(con.get("windows")),
                   "wall_s": num(cli.get("wall_s")), "status": r["status"],
                   "status_reason": (r.get("error") or cli.get("stderr") or "") if r["status"] != "ok" else "",
                   "consensus_p50_um": num(con.get("p50")), "outside_nucleus_tolerance": "" if out_nuc is None else int(out_nuc),
                   "outside_tissue_tolerance": "" if out_tis is None else int(out_tis), "passed_share_nucleus_level": num(inp.get("passed_nucleus")),
                   "passed_share_tissue_level": num(inp.get("passed_tissue")), "n_windows_measured": num(inp.get("n_measured")),
                   "in_process_tier": WORD.get(inp.get("tier"), inp.get("tier") or ""), "exit_code": cli.get("exit", "")}
            row["tier_agrees_with_in_process"] = "" if not inp.get("tier") else int(WORD.get(inp["tier"], inp["tier"]) == row["tier"])
            rows.append(row)
    return rows


RUN_COLUMNS = ["section", "cohort", "eligible_for_independent_score", "corruption", "level", "planted_added_p90_um", "tier", "tier_statistic_um",
               "tier_statistic_name", "covered_share", "reasons", "consensus_residual_um", "consensus_windows", "wall_s", "status", "status_reason",
               "consensus_p50_um", "outside_nucleus_tolerance", "outside_tissue_tolerance", "passed_share_nucleus_level", "passed_share_tissue_level",
               "n_windows_measured", "in_process_tier", "tier_agrees_with_in_process", "exit_code"]


def write(path, columns, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def decisions(runs):
    groups = defaultdict(list)
    for r in runs:
        if r["status"] == "ok":
            groups[(r["cohort"], r["corruption"], r["level"])].append(r)
    failed = defaultdict(int)
    for r in runs:
        if r["status"] != "ok":
            failed[(r["cohort"], r["corruption"], r["level"])] += 1
    order = {c: i for i, c in enumerate(COHORTS)}
    seen = []
    for r in runs:
        k = (r["cohort"], r["corruption"], r["level"])
        if k not in seen:
            seen.append(k)
    out = []
    for key in sorted(seen, key=lambda k: (order[k[0]], CORRUPTIONS.index(k[1]), seen.index(k))):
        rs = groups.get(key, [])
        row = {"cohort": key[0], "corruption": key[1], "level": key[2], "n_sections": len(rs), "n_not_ok": failed.get(key, 0),
               "accepted_nucleus": sum(r["tier"] == "Nucleus-verified" for r in rs), "accepted_tissue_only": sum(r["tier"] == "Tissue-verified" for r in rs),
               "pending": sum(r["tier"] == "Pending" for r in rs)}
        for label, tol_col, accepted in (("nucleus_tol_3um", "outside_nucleus_tolerance", ("Nucleus-verified",)),
                                         ("tissue_tol_28um", "outside_tissue_tolerance", ("Nucleus-verified", "Tissue-verified"))):
            known = [r for r in rs if r[tol_col] != ""]
            acc = [r for r in known if r["tier"] in accepted]
            non = [r for r in known if r["tier"] not in accepted]
            out_ = lambda xs: sum(int(r[tol_col]) == 1 for xs_ in [xs] for r in xs_)
            a_out, a_in = out_(acc), len(acc) - out_(acc)
            n_out, n_in = out_(non), len(non) - out_(non)
            row.update({f"{label}_accepted_within": a_in, f"{label}_accepted_outside": a_out,
                        f"{label}_not_accepted_within": n_in, f"{label}_not_accepted_outside": n_out})
            total_out = a_out + n_out
            row[f"{label}_accepted_outside_over_accepted"] = f"{a_out}/{len(acc)}"
            row[f"{label}_accepted_outside_over_accepted_rate"] = "" if not acc else f"{a_out / len(acc):.4f}"
            row[f"{label}_accepted_outside_over_accepted_ci95"] = "-".join(cp(a_out, len(acc))) if acc else ""
            row[f"{label}_accepted_outside_over_outside"] = f"{a_out}/{total_out}"
            row[f"{label}_accepted_outside_over_outside_rate"] = "" if not total_out else f"{a_out / total_out:.4f}"
            row[f"{label}_accepted_outside_over_outside_ci95"] = "-".join(cp(a_out, total_out)) if total_out else ""
        out.append(row)
    return out


def decision_columns():
    cols = ["cohort", "corruption", "level", "n_sections", "n_not_ok", "accepted_nucleus", "accepted_tissue_only", "pending"]
    for label in ("nucleus_tol_3um", "tissue_tol_28um"):
        cols += [f"{label}_{s}" for s in ("accepted_within", "accepted_outside", "not_accepted_within", "not_accepted_outside",
                                         "accepted_outside_over_accepted", "accepted_outside_over_accepted_rate", "accepted_outside_over_accepted_ci95",
                                         "accepted_outside_over_outside", "accepted_outside_over_outside_rate", "accepted_outside_over_outside_ci95")]
    return cols


def sweep(runs, cohort_of):
    main = {(r["section"], r["corruption"], r["level"]): r for r in runs}
    raw = [r for r in load(f"{RAW}/*_sweep.jsonl") if r["status"] == "ok"]
    entries = []
    for r in raw:
        t = r["inproc"]["tier"]
        entries.append({"section": r["section"], "cohort": cohort_of[r["section"]], "corruption": r["corruption"], "level": r["level"],
                        "limit_kind": r["limit_kind"], "limit": float(r["limit"]), "tier": WORD.get(t, t),
                        "planted_added_p90_um": r["planted_added_p90_um"], "statistic": r["inproc"]["residual_um"]})
    for (sec, kind, level), m in main.items():
        if kind in SWEEP_KINDS and m["status"] == "ok" and m["in_process_tier"]:
            for lk, d in (("nucleus", NUCLEUS_TOL), ("tissue", TISSUE_TOL)):
                entries.append({"section": sec, "cohort": m["cohort"], "corruption": kind, "level": level, "limit_kind": lk, "limit": d,
                                "tier": m["in_process_tier"], "planted_added_p90_um": float(m["planted_added_p90_um"]), "statistic": m["tier_statistic_um"]})
    out = []
    for cohort in COHORTS:
        for lk, limits, tol, accepted in (("nucleus", NUC_LIMITS, NUCLEUS_TOL, ("Nucleus-verified",)), ("tissue", TIS_LIMITS, TISSUE_TOL, ("Nucleus-verified", "Tissue-verified"))):
            for limit in limits:
                es = [e for e in entries if e["cohort"] == cohort and e["limit_kind"] == lk and e["limit"] == float(limit)]
                if not es:
                    continue
                acc = [e for e in es if e["tier"] in accepted]
                is_out = lambda e: round(float(e["planted_added_p90_um"]), 6) > tol
                a_out = sum(is_out(e) for e in acc)
                n_out = sum(is_out(e) for e in es)
                out.append({"cohort": cohort, "limit_kind": lk, "limit_um": limit, "matching_tolerance_um": tol, "n_runs": len(es), "n_accepted": len(acc),
                            "share_accepted": f"{len(acc) / len(es):.4f}", "n_accepted_outside": a_out,
                            "share_accepted_outside_of_accepted": "" if not acc else f"{a_out / len(acc):.4f}",
                            "share_accepted_outside_of_all_runs": f"{a_out / len(es):.4f}", "n_outside": n_out,
                            "share_accepted_outside_of_outside": "" if not n_out else f"{a_out / n_out:.4f}"})
    return out, entries


def main():
    t1 = read_tsv(f"{RAW}/cohorts_T1_benchmark_composition.tsv")
    sections = [r["section_id"] for r in t1 if r["technology"].startswith("Xenium")]
    cohort_of = {r["section_id"]: relabel(r["section_id"], r["cohort"]) for r in t1}
    eligible_of = {r["section_id"]: r["eligible"] for r in t1}
    runs = build_runs(sections, cohort_of, eligible_of)
    write(f"{OUT}/V1_runs.tsv", RUN_COLUMNS, runs)
    write(f"{OUT}/V1_decisions.tsv", decision_columns(), decisions(runs))
    summary, entries = sweep(runs, cohort_of)
    write(f"{OUT}/V1_limit_sweep.tsv", list(summary[0].keys()), summary)
    write(f"{OUT}/V1_limit_sweep_runs.tsv", ["section", "cohort", "corruption", "level", "limit_kind", "limit", "tier", "planted_added_p90_um", "statistic"], entries)
    par = load(f"{RAW}/parity.jsonl")
    if par:
        cols = ["section", "corruption", "level", "limit_kind", "limit", "informative", "default_tier", "cli_tier", "cli_statistic", "sweep_tier", "sweep_statistic", "cli_exit", "cli_wall_s"]
        write(f"{OUT}/V1_parity.tsv", cols, par)
    print(len(runs), "runs", sum(r["status"] == "ok" for r in runs), "ok")


if __name__ == "__main__":
    main()
