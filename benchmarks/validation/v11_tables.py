import csv
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = f"{ROOT}/results/validation"
SRC = sys.argv[1]
LIMITS = [2.0, 2.5, 3.0, 3.5, 4.0]
SHARES = [0.85, 0.90, 0.95]
SECTIONS = [l.split()[0] for l in open(f"{HERE}/v6_v1_sections.txt") if l.strip()]
LABEL = {"nucleus_verified": "Nucleus-verified", "tissue_verified": "Tissue-verified", "pending": "Pending"}
STORED_RECORDS = [("colon_cancer", "rotation", "30"), ("colon_cancer", "scale", "30")]
RUN_COLUMNS = ["section", "record", "corruption", "level", "nucleus_limit_um", "passing_share", "tier", "statistic_um",
               "passed_share_nucleus_level", "passed_share_tissue_level", "covered_share", "largest_unread_share",
               "windows_measured", "windows", "demoted_by_bootstrap", "bootstrap_p90_upper_um", "reasons", "status"]


def write(name, cols, rows):
    with open(f"{OUT}/{name}", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter="\t", extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def load():
    rows = []
    for p in sorted(glob.glob(f"{SRC}/out/*.jsonl")):
        rows += [json.loads(l) for l in open(p) if l.strip()]
    out = []
    for r in rows:
        reasons = " | ".join([x for x in [r.get("measurement_reason")] + list(r.get("notes") or []) if x])
        out.append({"section": r["section"], "record": r["record"], "corruption": r["kind"] if r["kind"] != "translation" else "none",
                    "level": "" if r["kind"] == "translation" else r["level"], "nucleus_limit_um": r["limit"], "passing_share": r["share"],
                    "tier": LABEL.get(r.get("tier"), r.get("tier") or ""), "statistic_um": r.get("statistic") or "",
                    "passed_share_nucleus_level": r.get("passed_nucleus"), "passed_share_tissue_level": r.get("passed_tissue"),
                    "covered_share": r.get("covered_share"), "largest_unread_share": r.get("largest_unread_share"),
                    "windows_measured": r.get("n_measured"), "windows": r.get("n_windows"),
                    "demoted_by_bootstrap": "" if r.get("marginal") is None else int(bool(r["marginal"])),
                    "bootstrap_p90_upper_um": r.get("p90_upper_um"), "reasons": reasons, "status": r["status"] + (": " + r["error"] if r.get("error") else "")})
    order = {s: i for i, s in enumerate(SECTIONS)}
    out.sort(key=lambda r: (order[r["section"]], r["record"] != "stored_start_A", r["record"], r["nucleus_limit_um"], r["passing_share"]))
    return out


def stored():
    v1 = list(csv.DictReader(open(f"{OUT}/V6_V1_runs.tsv"), delimiter="\t"))
    tiers = {r["section"]: r for r in csv.DictReader(open(f"{OUT}/V6_tiers.tsv"), delimiter="\t") if r["start"] == "A"}
    return v1, tiers


def f(v):
    return None if v in ("", None) else float(v)


def reproduction(rows):
    v1, tiers = stored()
    problems, report = [], []
    default = {(r["section"], r["record"]): r for r in rows if r["nucleus_limit_um"] == 3.0 and r["passing_share"] == 0.90}
    targets = [(s, "stored_start_A", ("translation", "0")) for s in SECTIONS] + [(s, f"{k}_{l}", (k, l)) for s, k, l in STORED_RECORDS]
    for s, rec, (k, l) in targets:
        got = default.get((s, rec))
        ref = next((r for r in v1 if r["section"] == s and r["corruption"] == k and r["level"] == l), None)
        if got is None or ref is None:
            problems.append((s, rec, "missing"))
            continue
        checks = {"tier": got["tier"] == ref["tier"], "statistic": got["statistic_um"] != "" and abs(float(got["statistic_um"]) - float(ref["tier_statistic_um"])) < 1e-9,
                  "covered_share": abs(got["covered_share"] - float(ref["covered_share"])) < 1e-4,
                  "passed_nucleus": abs(got["passed_share_nucleus_level"] - float(ref["passed_share_nucleus_level"])) < 1e-4,
                  "passed_tissue": abs(got["passed_share_tissue_level"] - float(ref["passed_share_tissue_level"])) < 1e-4,
                  "windows_measured": got["windows_measured"] == int(float(ref["n_windows_measured"]))}
        if rec == "stored_start_A":
            t = tiers[s]
            checks["tier_V6_tiers"] = LABEL.get(t["tier"]) == got["tier"]
            checks["statistic_V6_tiers"] = abs(float(t["tissuetie_own_statistic_um"]) - float(got["statistic_um"])) < 1e-9
        bad = [c for c, ok in checks.items() if not ok]
        report.append((s, rec, got["tier"], got["statistic_um"], "reproduced" if not bad else "NOT reproduced: " + ",".join(bad)))
        if bad:
            problems.append((s, rec, ",".join(bad)))
    return problems, report


def kept(rows, section, record="stored_start_A"):
    return {(r["nucleus_limit_um"], r["passing_share"]): r["tier"] for r in rows if r["section"] == section and r["record"] == record}


def minimal(cells):
    return sorted(c for c in cells if not any(o != c and o[0] <= c[0] and o[1] >= c[1] for o in cells))


def summary(rows):
    out = []
    main = [r for r in rows if r["record"] == "stored_start_A"]
    for lim in LIMITS:
        for sh in SHARES:
            g = [r for r in main if r["nucleus_limit_um"] == lim and r["passing_share"] == sh]
            n = {t: sum(r["tier"] == t for r in g) for t in LABEL.values()}
            lost = ", ".join(r["section"] for r in g if r["tier"] != "Nucleus-verified")
            for metric, v in (("sections", len(g)), ("nucleus_verified", n["Nucleus-verified"]), ("tissue_verified", n["Tissue-verified"]), ("pending", n["Pending"])):
                out.append({"part": "setting", "subject": "12 Untouched sections", "nucleus_limit_um": lim, "passing_share": sh, "metric": metric, "value": v})
            out.append({"part": "setting", "subject": "12 Untouched sections", "nucleus_limit_um": lim, "passing_share": sh, "metric": "sections_without_nucleus_tier", "value": lost})
    for s in SECTIONS:
        t = kept(rows, s)
        nv = {c for c, v in t.items() if v == "Nucleus-verified"}
        for sh in SHARES:
            at = [l for l in LIMITS if (l, sh) in nv]
            out.append({"part": "section", "subject": s, "nucleus_limit_um": min(at) if at else "", "passing_share": sh, "metric": "smallest_limit_keeping_nucleus_tier", "value": min(at) if at else "none"})
        out.append({"part": "section", "subject": s, "nucleus_limit_um": "", "passing_share": "", "metric": "settings_keeping_nucleus_tier_of_15", "value": len(nv)})
        tight = minimal(nv)
        out.append({"part": "section", "subject": s, "nucleus_limit_um": "", "passing_share": "", "metric": "tightest_settings_keeping_nucleus_tier",
                    "value": "; ".join(f"{l:g} um at {sh:.2f}" for l, sh in tight) if tight else "none"})
        mono = [f"limit {a:g} to {b:g} at share {sh:.2f}" for sh in SHARES for a, b in zip(LIMITS, LIMITS[1:]) if (a, sh) in nv and (b, sh) not in nv]
        mono += [f"share {a:.2f} to {b:.2f} at limit {l:g}" for l in LIMITS for a, b in zip(SHARES, SHARES[1:]) if (l, b) in nv and (l, a) not in nv]
        out.append({"part": "section", "subject": s, "nucleus_limit_um": "", "passing_share": "", "metric": "monotone_exceptions", "value": "; ".join(mono) if mono else "none"})
    for s, k, l in STORED_RECORDS:
        rec = f"{k}_{l}"
        t = kept(rows, s, rec)
        for lim in LIMITS:
            for sh in SHARES:
                out.append({"part": "false_acceptance", "subject": f"{s} {k} {l} um", "nucleus_limit_um": lim, "passing_share": sh, "metric": "tier", "value": t[(lim, sh)]})
        acc = [c for c, v in t.items() if v in ("Nucleus-verified", "Tissue-verified")]
        out.append({"part": "false_acceptance", "subject": f"{s} {k} {l} um", "nucleus_limit_um": "", "passing_share": "", "metric": "settings_accepted_at_tissue_tier_or_better_of_15", "value": len(acc)})
        out.append({"part": "false_acceptance", "subject": f"{s} {k} {l} um", "nucleus_limit_um": "", "passing_share": "", "metric": "settings_nucleus_verified_of_15", "value": sum(v == "Nucleus-verified" for v in t.values())})
    return out


def main():
    rows = load()
    ok = [r for r in rows if r["status"] == "ok"]
    expect = len(SECTIONS) * len(LIMITS) * len(SHARES) + len(STORED_RECORDS) * len(LIMITS) * len(SHARES)
    print(f"{len(rows)} rows, {len(ok)} ok, expected {expect}")
    if len(ok) != expect or len(rows) != expect:
        for r in rows:
            if r["status"] != "ok":
                print("not ok:", r["section"], r["record"], r["nucleus_limit_um"], r["passing_share"], r["status"])
        sys.exit("incomplete")
    problems, report = reproduction(rows)
    for line in report:
        print("\t".join(map(str, line)))
    if problems:
        sys.exit(f"the default cell did not reproduce: {problems}")
    write("V11_runs.tsv", RUN_COLUMNS, rows)
    write("V11_summary.tsv", ["part", "subject", "nucleus_limit_um", "passing_share", "metric", "value"], summary(rows))
    print("written")


if __name__ == "__main__":
    main()
