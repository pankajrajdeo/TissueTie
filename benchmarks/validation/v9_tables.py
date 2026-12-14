import csv
import glob
import itertools
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, f"{ROOT}/benchmarks/comparators/common")
import eligibility as EL
import s1_sensitivity as S1

OUT = f"{ROOT}/results/validation"
V6 = sys.argv[1]
V9 = sys.argv[2] if len(sys.argv) > 2 else None
WHEEL = "c936bc65f"
SECTIONS = [l.strip() for l in open(f"{HERE}/v6_lists/xenv6.txt") if l.strip()]
EXTENDED = [l.strip() for l in open(f"{HERE}/v9_lists/sections.txt") if l.strip()]
CONDITIONS = [("pairs", "enough"), ("displaced", "ratio_ok"), ("best_displaced", "unique_ok"), ("halves", "halves_ok")]
PLACEMENTS = [("10x matrix", "10x shipped"), ("TissueTie start A", f"tissuetie/{WHEEL}/A"), ("TissueTie start B", f"tissuetie/{WHEEL}/B"), ("histoalign", "histoalign/default/A")]


def write(name, cols, rows):
    with open(f"{OUT}/{name}", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter="\t", extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def rnd(v, k=4):
    return "" if v is None or (isinstance(v, float) and np.isnan(v)) else (round(float(v), k) if isinstance(v, (float, np.floating)) else v)


def load_windows(folder, sections):
    frames = [pd.read_csv(f"{folder}/{s}_windows.tsv", sep="\t") for s in sections]
    return pd.concat(frames, ignore_index=True)


def combo_name(failed):
    return "+".join(failed) if failed else "none"


def reasons():
    w = load_windows(f"{V6}/indep", SECTIONS)
    for _, k in CONDITIONS:
        w[k] = w[k].astype(bool)
    w["read"] = w["read"].astype(bool)
    assert (w["read"] == w[[k for _, k in CONDITIONS]].all(axis=1)).all()
    combos = [combo_name(c) for r in range(len(CONDITIONS) + 1) for c in itertools.combinations([n for n, _ in CONDITIONS], r)]
    rows = []
    for sec in SECTIONS:
        labels = list(dict.fromkeys(w[w.section == sec].label))
        for label in labels:
            x = w[(w.section == sec) & (w.label == label)]
            row = {"section": sec, "label": label, "windows": len(x), "windows_read": int(x["read"].sum())}
            for n, k in CONDITIONS:
                row[f"failing_{n}"] = int((~x[k]).sum())
            counts = pd.Series([combo_name([n for n, k in CONDITIONS if not r[k]]) for _, r in x.iterrows()]).value_counts()
            for c in combos:
                row[f"failed_{c}"] = int(counts.get(c, 0))
            row.update(median_pairs=rnd(float(x["pairs"].median())), median_share=rnd(float(x["share"].median())), median_null_share=rnd(float(x["null_share"].median())))
            rows.append(row)
    cols = ["section", "label", "windows", "windows_read"] + [f"failing_{n}" for n, _ in CONDITIONS] + [f"failed_{c}" for c in combos] + ["median_pairs", "median_share", "median_null_share"]
    write("V9_window_reasons.tsv", cols, rows)
    return rows


def tsv(path):
    return list(csv.DictReader(open(path), delimiter="\t"))


def classify(eligible, n_read, p90, limit):
    if not (eligible and n_read >= EL.MIN_WINDOWS and p90 is not None):
        return "no assessable score"
    if limit is None:
        return "not certified"
    return "confirmed" if p90 <= limit else "contradicted"


def extended():
    tiers = {(r["section"], r["start"]): r for r in tsv(f"{OUT}/V6_tiers.tsv")}
    rows, per_window = [], []
    for sec in EXTENDED:
        cand = json.load(open(f"{V9}/indep_extended/{sec}_candidates.json"))
        new = {r["label"]: r for r in json.load(open(f"{V9}/indep_extended/{sec}_indep.json"))}
        old = {r["label"]: r for r in json.load(open(f"{V6}/indep/{sec}_indep.json"))}
        nw = pd.read_csv(f"{V9}/indep_extended/{sec}_windows.tsv", sep="\t")
        nw["pool"] = [S1.pool(*map(int, s[1:].split("_"))) for s in nw.window_id]
        per_window.append(nw)
        el_new = EL.readable(new.get("10x shipped"))
        el_old = EL.readable(old.get("10x shipped"))
        for name, label in PLACEMENTS:
            r, o = new[label], old[label]
            x = nw[(nw.label == label) & nw["read"].astype(bool)]
            assert r["n_read"] == len(x)
            if len(x):
                assert abs(np.percentile(x.vector_um, 50) - r["p50_um"]) < 1e-9 and abs(np.percentile(x.vector_um, 90) - r["p90_um"]) < 1e-9
            start = name[-1] if name.startswith("TissueTie") else None
            t = tiers.get((sec, start)) if start else None
            limit = float(t["certified_limit_um"]) if t and t["certified_limit_um"] else None
            if start:
                cn = classify(el_new, r["n_read"], r["p90_um"], limit) if limit is not None else "not certified"
                co = classify(el_old, o["n_read"], o["p90_um"], limit) if limit is not None else "not certified"
                assert (co == "no assessable score") == (t["classification"] == "certified-no-assessable-score") or limit is None
            else:
                cn = co = "not applicable (no certified limit)"
            rows.append({"section": sec, "placement": name, "label": label, "candidate_windows": cand["candidate_windows"], "windows_scored": r["n_windows"], "windows_read": r["n_read"],
                         "eligible": "yes" if el_new else "no", "median_um": rnd(r["p50_um"]), "p90_um": rnd(r["p90_um"]), "tier": t["tier"] if t else "", "certified_limit_um": limit if limit is not None else "",
                         "classification_extended_post_hoc": cn, "v6_windows_scored": o["n_windows"], "v6_windows_read": o["n_read"], "v6_eligible": "yes" if el_old else "no",
                         "v6_median_um": rnd(o["p50_um"]), "v6_p90_um": rnd(o["p90_um"]), "v6_classification": t["classification"] if t else cn if not start else co})
    cols = ["section", "placement", "label", "candidate_windows", "windows_scored", "windows_read", "eligible", "median_um", "p90_um", "tier", "certified_limit_um", "classification_extended_post_hoc",
            "v6_windows_scored", "v6_windows_read", "v6_eligible", "v6_median_um", "v6_p90_um", "v6_classification"]
    write("V9_extended.tsv", cols, rows)
    pw = pd.concat(per_window, ignore_index=True)
    pw["vector_um"] = pw["vector_um"].round(4)
    pw[["section", "label", "window_id", "pool", "read", "vector_um", "pairs", "share", "null_share", "worst_null_share", "half_spread_um", "half_share_floor", "enough", "ratio_ok", "unique_ok", "halves_ok"]].to_csv(
        f"{OUT}/V9_extended_windows.tsv", sep="\t", index=False, lineterminator="\n")
    return rows


if __name__ == "__main__":
    r = reasons()
    print(len(r))
    if V9:
        print(len(extended()))
