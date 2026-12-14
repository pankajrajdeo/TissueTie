import csv
import glob
import json
import os
import re
import statistics
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, f"{ROOT}/benchmarks/comparators/common")
import eligibility as EL
import s1_sensitivity as S1
import tier_floors as TF

SRC = sys.argv[1]
OUT = f"{ROOT}/results/validation"
WHEEL = "c936bc65f"
COHORT = "Untouched"
NUC, TIS = 3.0, 28.0
DISPLAY = {"tissuetie": "TissueTie", "histoalign": "histoalign", "histology_align": "histology_align", "valis": "VALIS", "wsireg": "wsireg", "palom": "palom", "pharaoh": "PHARAOH",
           "accredit": "ACCREDIT", "cv_sift": "SIFT + RANSAC (OpenCV)", "elastix": "elastix"}
TRANSFORMS = ["flip", "rot180", "offset10pct", "rot5", "rot30", "rot90", "scale1.1", "crop70 (layer cropped)", "crop70 (H&E cropped)", "warp"]


def tsv(path):
    return list(csv.DictReader(open(path), delimiter="\t"))


def write(name, cols, rows):
    with open(f"{OUT}/{name}", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter="\t", extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def rnd(v, k=4):
    return "" if v is None or (isinstance(v, float) and np.isnan(v)) else (round(v, k) if isinstance(v, float) else v)


sections = [r["section"] for r in tsv(f"{HERE}/v6_section_info.tsv")]
info = {r["section"]: r for r in tsv(f"{HERE}/v6_section_info.tsv")}
settings = tsv(f"{HERE}/v6_settings.tsv")


def load_runs():
    out = {}
    for p in glob.glob(f"{SRC}/runs/runs/*/*/*/*/*/*/result.json"):
        parts = p.split("/runs/runs/")[1].split("/")
        run_set, tool, setting, start, planted, section = parts[:6]
        d = json.load(open(p))
        d.update(run_set=run_set, tool=tool, setting=setting, start=start, planted=planted, section=section)
        out[(run_set, tool, setting, start, planted, section)] = d
    return out


runs = load_runs()


def tier_of(d):
    m = re.search(r"tier (\w+)$", d.get("notes", "") or "")
    return m.group(1) if m else "pending"


def own_stat(d):
    m = re.search(r"([\d.]+) um on tissue the fit did not see", d.get("notes", "") or "")
    return float(m.group(1)) if m else None


def num(d, k):
    v = d.get(k)
    return rnd(float(v)) if v not in (None, "") else ""


def runs_table():
    rows = []
    for s in settings:
        for start in ("A", "B"):
            for sec in sections:
                d = runs.get(("v6x", s["tool_id"], s["setting"], start, "none", sec))
                row = {"tool": s["tool"], "tool_id": s["tool_id"], "setting": s["setting"], "start": start, "section": sec, "cohort": COHORT, "species": info[sec]["species"]}
                if d is None:
                    row.update(status="not run", error="no result.json was written for this cell")
                else:
                    st = {"ok": "ok", "failed": "failed", "not_applicable": "not applicable"}.get(d["status"], d["status"])
                    ok = d["status"] == "ok"
                    row.update(status=st, p90_um=num(d, "p90_um") if ok else "", median_um=num(d, "median_um") if ok else "", max_um=num(d, "max_um") if ok else "",
                               within_5um=int(float(d["p90_um"]) <= 5.0) if ok else "", start_p90_um=num(d, "start_p90_um"), wall_s=num(d, "wall_s"), peak_rss_mb=num(d, "peak_rss_mb"),
                               error=(d.get("error") or "").replace("\t", " ").replace("\n", " ")[:300], tier=tier_of(d) if s["tool_id"] == "tissuetie" and ok else "")
                rows.append(row)
    cols = ["tool", "tool_id", "setting", "start", "section", "cohort", "species", "status", "p90_um", "median_um", "max_um", "within_5um", "start_p90_um", "wall_s", "peak_rss_mb", "tier", "error"]
    write("V6_sections_runs.tsv", cols, rows)
    return rows


def consensus_inputs():
    ind = {}
    for p in glob.glob(f"{SRC}/indep/*_indep.json"):
        for r in json.load(open(p)):
            ind[(r["section"], r["label"])] = r
    wins = []
    for p in glob.glob(f"{SRC}/indep/*_windows.tsv"):
        wins.append(pd.read_csv(p, sep="\t"))
    w = pd.concat(wins, ignore_index=True) if wins else pd.DataFrame(columns=["section", "label", "window_id", "read", "vector_um"])
    w["pool"] = [S1.pool(*map(int, s[1:].split("_"))) for s in w.window_id]
    return ind, w


ind, W = consensus_inputs()
LABEL = {"tissuetie_A": f"tissuetie/{WHEEL}/A", "tissuetie_B": f"tissuetie/{WHEEL}/B", "histoalign": "histoalign/default/A", "shipped": "10x shipped"}
S1.LABELS.update(LABEL)


def eligible(sec):
    return EL.readable(ind.get((sec, "10x shipped")))


def readn(sec, key):
    r = ind.get((sec, LABEL[key]))
    return None if r is None else r["n_read"]


def cls(d, n):
    if n < EL.MIN_WINDOWS:
        return "not assessable (fewer than 15 paired windows)"
    if d < -0.5:
        return "TissueTie lower by more than 0.5 um"
    if d > 0.5:
        return "TissueTie higher by more than 0.5 um"
    return "within 0.5 um"


def consensus_table():
    rows = []
    sets = {"all windows": ("fit", "select", "report"), "outside the fit pool (select + report)": ("select", "report"), "report pool only": ("report",)}
    for sec in sections:
        el = eligible(sec)
        base = {"section": sec, "cohort": COHORT, "eligible": "yes" if el else "no", "windows_read_10x_matrix": readn(sec, "shipped"), "windows_read_tissuetie_A": readn(sec, "tissuetie_A"),
                "windows_read_tissuetie_B": readn(sec, "tissuetie_B"), "windows_read_histoalign": readn(sec, "histoalign")}
        for k, name in (("shipped", "10x_matrix"), ("tissuetie_A", "tissuetie_A"), ("tissuetie_B", "tissuetie_B"), ("histoalign", "histoalign")):
            r = ind.get((sec, LABEL[k]))
            base[f"p50_{name}_um"] = rnd(r["p50_um"]) if r and r.get("p50_um") is not None else ""
            base[f"p90_{name}_um"] = rnd(r["p90_um"]) if r and r.get("p90_um") is not None else ""
        for start in ("A", "B"):
            for ref, rk in (("histoalign", "histoalign"), ("10x matrix", "shipped")):
                for sn, pools in sets.items():
                    d = S1.paired(W, sec, f"tissuetie_{start}", rk, pools)
                    n = int(len(d))
                    m = float(np.median(d)) if n else float("nan")
                    rows.append({**base, "tissuetie_start": start, "reference": ref, "window_set": sn, "paired_windows": n, "median_difference_um": rnd(m), "classification": cls(m, n) if n else "no paired window"})
    cols = ["section", "cohort", "eligible", "windows_read_10x_matrix", "windows_read_tissuetie_A", "windows_read_tissuetie_B", "windows_read_histoalign",
            "p50_10x_matrix_um", "p90_10x_matrix_um", "p50_tissuetie_A_um", "p90_tissuetie_A_um", "p50_tissuetie_B_um", "p90_tissuetie_B_um", "p50_histoalign_um", "p90_histoalign_um",
            "tissuetie_start", "reference", "window_set", "paired_windows", "median_difference_um", "classification"]
    write("V6_consensus.tsv", cols, rows)
    return rows


def tiers_table():
    rows = []
    for start in ("A", "B"):
        for sec in sections:
            d = runs.get(("v6x", "tissuetie", WHEEL, start, "none", sec))
            r = ind.get((sec, LABEL[f"tissuetie_{start}"]))
            el = eligible(sec)
            n = r["n_read"] if r else 0
            p90 = r["p90_um"] if r and r.get("p90_um") is not None else None
            assessable = bool(el and r and n >= EL.MIN_WINDOWS and p90 is not None)
            tier = tier_of(d) if d is not None and d["status"] == "ok" else ("failed" if d is not None else "not run")
            limit = NUC if tier == "nucleus_verified" else TIS if tier == "tissue_verified" else None
            if limit is None:
                c = "not certified"
            elif not assessable:
                c = "certified-no-assessable-score"
            elif p90 > limit:
                c = "certified-and-contradicted"
            else:
                c = "certified-and-confirmed"
            rows.append({"section": sec, "cohort": COHORT, "start": start, "tier": tier, "tissuetie_own_statistic_um": rnd(own_stat(d)) if d else "", "consensus_p90_um": rnd(p90) if p90 is not None else "",
                         "consensus_windows_read": n if r else "", "eligible": "yes" if el else "no", "certified_limit_um": limit if limit else "", "classification": c,
                         "reason_not_assessable": "" if (c != "certified-no-assessable-score") else ("the 10x matrix reads fewer than 15 windows" if not el else "TissueTie's placement reads fewer than 15 windows")})
    cols = ["section", "cohort", "start", "tier", "tissuetie_own_statistic_um", "consensus_p90_um", "consensus_windows_read", "eligible", "certified_limit_um", "classification", "reason_not_assessable"]
    write("V6_tiers.tsv", cols, rows)
    return rows


def planted_table():
    pp = {}
    for p in glob.glob(f"{SRC}/other/perpiece_*.json"):
        for r in json.load(open(p)):
            pp[(r["section"], r["planted"])] = r
    rows = []
    for tr in TRANSFORMS:
        raw = "crop70" if tr.startswith("crop70") else tr
        for tool, setting, key_set in (("tissuetie", WHEEL, "v6h" if "H&E" in tr else "v6t"), ("histoalign", "default", "v6h")):
            if tr == "crop70 (layer cropped)" and tool == "histoalign":
                continue
            for sec in sections:
                d = runs.get((key_set, tool, setting, "A", raw, sec))
                row = {"section": sec, "cohort": COHORT, "transform": tr, "tool": DISPLAY[tool], "setting": setting, "planted_side": "H&E" if key_set == "v6h" else "layer"}
                if d is None:
                    row.update(status="not run")
                else:
                    ok = d["status"] == "ok"
                    shown, how = (float(d["median_um"]) if ok else None), "global transform"
                    q = pp.get((sec, raw)) if (tool == "histoalign" and raw == "warp") else None
                    if q and ok:
                        shown, how = float(q["per_piece_median_um"]), "per-block transforms"
                    row.update(status={"ok": "ok", "failed": "failed", "not_applicable": "not applicable"}.get(d["status"], d["status"]), start_median_um=num(d, "start_median_um"),
                               median_um=num(d, "median_um") if ok else "", p90_um=num(d, "p90_um") if ok else "", scored_median_um=rnd(shown) if shown is not None else "", scored_how=how if ok else "",
                               within_3um=int(shown <= 3.0) if shown is not None else "", tier=tier_of(d) if tool == "tissuetie" and ok else "", prep_s=num(d, "prep_s"), wall_s=num(d, "wall_s"),
                               peak_rss_mb=num(d, "peak_rss_mb"), error=(d.get("error") or "").replace("\t", " ").replace("\n", " ")[:300])
                rows.append(row)
    cols = ["section", "cohort", "transform", "tool", "setting", "planted_side", "status", "start_median_um", "median_um", "p90_um", "scored_median_um", "scored_how", "within_3um", "tier", "prep_s", "wall_s", "peak_rss_mb", "error"]
    write("V6_planted.tsv", cols, rows)
    return rows


if __name__ == "__main__":
    a = runs_table()
    b = consensus_table()
    c = tiers_table()
    d = planted_table()
    print(len(a), len(b), len(c), len(d))
