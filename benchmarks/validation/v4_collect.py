import csv
import glob
import json
import os
import statistics
import sys

STARTS = [("as_shipped", "As shipped"), ("rotate30", "Rotate 30"), ("flip", "Flip"), ("scale1.1", "Scale 1.1"), ("crop70", "Crop 70 (layer)")]
SECTIONS = ["brain_gbm", "breast_5k", "cervix_5k", "crc_io", "heart", "liver_cancer", "ovary_5k", "prostate_5k", "tonsil_flh", "tonsil_rfh"]
CONFIGS = ["Supplied placement only", "Image-feature proposal only", "Tissue-outline proposal only",
           "All proposals with selection, no polish", "Full", "Full with elastic refinement"]
COLUMNS = ["section", "start", "configuration", "source", "error_p90_um", "within_3um", "beyond_100um", "tier", "wall_s", "status",
           "error_median_um", "tier_source", "tier_basis", "wall_basis", "detail"]


def fmt(v, digits=3):
    return "" if v is None else round(float(v), digits)


def row(section, start, config, source, err, tier, wall, status, **extra):
    p90 = None if err is None else err.get("p90_um")
    out = {"section": section, "start": start, "configuration": config, "source": source, "error_p90_um": fmt(p90),
           "within_3um": "" if p90 is None else str(p90 <= 3.0).lower(), "beyond_100um": "" if p90 is None else str(p90 > 100.0).lower(),
           "tier": tier or "", "wall_s": fmt(wall, 1), "status": status,
           "error_median_um": fmt(None if err is None else err.get("median_um")), "tier_source": "", "tier_basis": "", "wall_basis": "", "detail": ""}
    out.update(extra)
    return out


def rows_for(section, key, label, stored, harness):
    out = []
    s = stored
    out.append(row(section, label, CONFIGS[0], "stored_record", s["supplied"], s["supplied"]["tier"], None, "ok",
                   tier_source="stored_record", tier_basis="report windows (the start's own measurement in the stored run)",
                   wall_basis="nothing computed", detail="the starting frame as supplied, unchanged"))
    f = s["features"]
    h = harness.get("measured", {}) if harness else {}
    if f is None:
        out.append(row(section, label, CONFIGS[1], "stored_record", None, None, None, "no_proposal",
                       detail="the image-feature proposer returned no candidate in the stored run"))
    else:
        out.append(row(section, label, CONFIGS[1], "stored_record", f, (h.get("features") or {}).get("tier"), f["wall_s"], "ok",
                       tier_source="harness_run", tier_basis="report windows", wall_basis="stored stage times: reference read and feature matching",
                       detail=f"{f['name']} (the candidate with most inliers); {f['n_inliers']} inliers"))
    fp = (harness or {}).get("footprint")
    if fp is None:
        out.append(row(section, label, CONFIGS[2], "harness_run", None, None, None, "no_proposal", detail="no footprint candidate"))
    else:
        wall = (harness.get("tissue_mask_s") or 0) + harness["footprint_wall_s"]
        out.append(row(section, label, CONFIGS[2], "harness_run", fp["error"], (h.get("footprint") or {}).get("tier"), wall, "ok",
                       tier_source="harness_run", tier_basis="report windows", wall_basis="tissue mask plus footprint proposal, measurement not included",
                       detail=f"{fp['name']} (highest footprint overlap {fp['coarse_iou']})"))
    n = s["nopolish"]
    if n is None:
        out.append(row(section, label, CONFIGS[3], "stored_record", None, None, None, "not_in_record",
                       detail="the chosen candidate is a warp whose field the record does not keep"))
    else:
        out.append(row(section, label, CONFIGS[3], "stored_record", n, (h.get("nopolish") or {}).get("tier"), n["wall_s"], "ok",
                       tier_source="harness_run", tier_basis="report windows", wall_basis="stored wall time minus the stored polish stage",
                       detail=f"{n['name']}; the stored polish stage took {n['polish_s']} s"))
    full = s["full"]
    out.append(row(section, label, CONFIGS[4], "stored_record", full, full["tier"], full["wall_s"], full["status"],
                   tier_source="stored_record", tier_basis="report windows", wall_basis="stored wall time of tissuetie align",
                   detail=f"proposer {full['proposer']}; polished {str(full['polished']).lower()}"))
    e = (harness or {}).get("elastic")
    if e is None:
        out.append(row(section, label, CONFIGS[5], "harness_run", None, None, None, "missing", detail="no harness result"))
    elif "p90_um" not in e:
        out.append(row(section, label, CONFIGS[5], "harness_run", None, None, e.get("wall_s"), "failed", detail=("the call ended with a segmentation fault (exit %s) after the nucleus line; last stderr line: %s" % (e.get("exit"), e.get("error", ""))) if e.get("exit") == -11 else e.get("error", ""),
                       wall_basis="whole call"))
    else:
        attempted = e.get("evidence_elastic") is not None
        kept = "elastic" in (e.get("proposer") or "")
        out.append(row(section, label, CONFIGS[5], "harness_run", e, e["tier"], e["align_wall_s"], "ok",
                       tier_source="harness_run", tier_basis="report windows", wall_basis="wall time of tissuetie align",
                       detail=f"elastic refinement attempted {str(attempted).lower()}; kept {str(kept).lower()}; proposer {e['proposer']}"))
    return out


def summarize(rows):
    out = []
    for key, label in STARTS:
        for config in CONFIGS:
            g = [r for r in rows if r["start"] == label and r["configuration"] == config]
            ok = [r for r in g if r["error_p90_um"] != ""]
            p90 = [r["error_p90_um"] for r in ok]
            med = [r["error_median_um"] for r in ok]
            tiers = {}
            for r in g:
                t = r["tier"] or ("no output" if r["error_p90_um"] == "" else "none")
                tiers[t] = tiers.get(t, 0) + 1
            out.append({"start": label, "configuration": config, "sections": len(g), "sections_with_output": len(ok),
                        "median_error_p90_um": fmt(statistics.median(p90)) if p90 else "",
                        "median_error_median_um": fmt(statistics.median(med)) if med else "",
                        "n_within_3um": sum(1 for r in g if r["within_3um"] == "true"),
                        "n_beyond_100um": sum(1 for r in g if r["beyond_100um"] == "true"),
                        "tiers": "; ".join(f"{k}: {v}" for k, v in sorted(tiers.items()))})
    return out


def main():
    stored = json.load(open(sys.argv[1]))
    harness_dir, out_dir = sys.argv[2], sys.argv[3]
    rows = []
    for key, label in STARTS:
        for section in SECTIONS:
            path = f"{harness_dir}/{key}__{section}.json"
            harness = json.load(open(path)) if os.path.exists(path) else None
            rows += rows_for(section, key, label, stored[f"{key}|{section}"], harness)
    os.makedirs(out_dir, exist_ok=True)
    with open(f"{out_dir}/V4_runs.tsv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    summary = summarize(rows)
    with open(f"{out_dir}/V4_summary.tsv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0]), delimiter="\t")
        w.writeheader()
        w.writerows(summary)
    print(len(rows), "rows", len(summary), "summary rows")


if __name__ == "__main__":
    main()
