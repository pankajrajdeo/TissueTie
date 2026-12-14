import csv, re, sys
from collections import defaultdict
import numpy as np

src, dst = sys.argv[1], sys.argv[2]
PLACEMENT = sys.argv[3] if len(sys.argv) > 3 else None
rows = [r for r in csv.DictReader(open(src), delimiter="\t") if r["setting"] != "common"]
INPUT_CLASS = {"cv_sift": "generic", "palom": "generic", "elastix": "generic", "wsireg": "generic", "valis": "generic", "pharaoh": "generic",
               "accredit": "generic", "histoalign": "native", "histology_align": "native", "tissuetie": "native", "vendor": "vendor"}
NATIVE_SETTINGS = {("accredit", "native"), ("histology_align", "default"), ("histology_align", "recommended"), ("histology_align", "memfit")}
f = lambda v: float(v) if v not in ("", None) else np.nan


TISSUE = {"brain_gbm": "brain", "breast_5k": "breast", "breast_rep1": "breast", "breast_rep2": "breast", "cervix_5k": "cervix", "crc_io": "colorectal", "heart": "heart",
          "liver_cancer": "liver", "mouse_colon": "colon (mouse)", "ovary_5k": "ovary", "prostate_5k": "prostate", "skin_melanoma_5k": "skin", "tonsil_flh": "tonsil", "tonsil_rfh": "tonsil",
          "kidney_ccrcc": "kidney", "mouse_femur_formic": "femur (mouse)", "lymph_node_5k": "lymph node", "pancreas_cancer": "pancreas",
          "crc_P1": "colorectal", "crc_P2": "colorectal", "crc_P5": "colorectal"}
DEV = {"crc_P1"}
STAGE_HINT = {"histoalign": "nuclear-channel feature matching and its final fit", "accredit": "feature-based rigid fit followed by its refinement", "cv_sift": "plain SIFT matching with a similarity fit, no window check",
              "pharaoh": "its keypoint matching and fit", "palom": "keypoint search then registration", "wsireg": "its feature-based initial transform", "valis": "its rigid then micro-rigid stages",
              "elastix": "intensity-based rigid then b-spline", "histology_align": "its feature fit on the common files", "tissuetie": "TissueTie"}


def label(tool, setting):
    if tool == "tissuetie":
        return "tissuetie 7f2df43 (first contact)" if setting == "c7f2df43" else ("tissuetie 50f744c (before)" if setting == "default" else "tissuetie " + setting[1:] + " (final wheel)")
    return tool


def input_class(tool, setting, run_set):
    c = INPUT_CLASS.get(tool, "")
    if (tool, setting) in NATIVE_SETTINGS:
        c = "native"
    if c == "generic":
        return "generic, 1 um/px" if run_set == "set1f" else "generic, 2 um/px"
    return c


def stat(g):
    ok = [r for r in g if r["status"] == "ok"]
    fl = [r for r in g if r["status"] == "failed"]
    na = [r for r in g if r["status"] == "not_applicable"]
    scored = ok + fl
    return ok, fl, na, scored


def fmt(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "-"
    return "%.2f" % v if v < 10 else "%.0f" % v


def med(vals):
    vals = [v for v in vals if not np.isnan(v)]
    return float(np.median(vals)) if vals else np.nan


out = []
groups = defaultdict(list)

for r in rows:
    groups[(r["run_set"], r["start"], r["tool"], r["setting"], r["planted"])].append(r)

def beats(run_set_, ks_all, secs):
    tt = {}
    for start in ("A", "B"):
        for k in ks_all:
            if k[1] == start and k[2] == "tissuetie" and k[3] == "c7f2df43":
                tt[start] = {r["section"]: r for r in groups[k]}
    if tt:
        out.append(f"#### where another tool beats TissueTie 7f2df43 ({run_set_}); a reading list for the measurement agent; 'beats' means 'lands closer to the shipped matrix', stage named is plausible and untested\n")
        for start in ("A", "B"):
            if start not in tt:
                continue
            for x in secs:
                tr = tt[start].get(x)
                if tr is None or tr["status"] == "not_applicable":
                    continue
                tv = f(tr["p90_um"])
                tstat = "failed" if tr["status"] == "failed" else "ran"
                beat = []
                for k in ks_all:
                    if k[1] != start or k[2] == "tissuetie":
                        continue
                    r = {y["section"]: y for y in groups[k]}.get(x)
                    if r is None or r["status"] != "ok":
                        continue
                    v = f(r["p90_um"])
                    if v < tv:
                        beat.append((v, k, tv - v))
                if not beat:
                    continue
                beat.sort(key=lambda b: b[0])
                stage = "proposal or placement (candidate search, keep rule)" if tv > 20 else "final fit or refinement"
                names = ", ".join(f"{b[1][2]}/{b[1][3]} {fmt(b[0])} um (margin {fmt(b[2])})" for b in beat[:4]) + (f" and {len(beat) - 4} more" if len(beat) > 4 else "")
                out.append(f"- start {start}, {x} ({TISSUE.get(x, '')}): TissueTie {tstat} at p90 {fmt(tv)} um (tier {re.search(r'tier (\w+)$', tr.get('notes', '') or '').group(1) if re.search(r'tier (\w+)$', tr.get('notes', '') or '') else 'none'}), beaten by {names}; plausible stage: {stage}.")
        out.append("")


out.append("## Set 1: 10x Xenium colorectal pairs, landmark error (um) at the 8 keypoints, median / p90 per pair\n")
for run_set, title in (("set1", "2 um/px common files for generic tools; native files for native tools"), ("set1f", "1 um/px common files (finer run)")):
    for start in ("A", "B"):
        ks = sorted(k for k in groups if k[0] == run_set and k[1] == start and k[4] == "none")
        if not ks:
            continue
        out.append(f"### {run_set}, start {start} ({'as shipped' if start == 'A' else 'pre-oriented'}), {title}\n")
        out.append("| tool | setting | input class | crc_P1 (development pair, not in the summary) | crc_P2 | crc_P5 | ran / failed / NA of P2, P5 | median of medians (P2, P5), failures in denominator | median of medians (P2, P5), finished only | P2, P5 within 5 um (p90) | wall s (median, 3 pairs) | peak GB (max, 3 pairs) |")
        out.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
        for k in ks:
            g = groups[k]
            by = {r["section"]: r for r in g}
            cells = []
            for s_ in ("crc_P1", "crc_P2", "crc_P5"):
                r = by.get(s_)
                if r is None:
                    cells.append("not run")
                elif r["status"] == "not_applicable":
                    cells.append("NA")
                else:
                    tag = "" if r["status"] == "ok" else " (failed)"
                    m = re.search(r"tier (\w+)$", r.get("notes", "") or "")
                    if m and k[2] == "tissuetie":
                        tag += f" [tier {m.group(1)}]"
                    cells.append(f"{fmt(f(r['median_um']))} / {fmt(f(r['p90_um']))}{tag}")
            sc = [r for r in g if r["section"] in ("crc_P2", "crc_P5")]
            ok, fl, na, scored = stat(sc)
            within = sum(1 for r in ok if f(r["p90_um"]) <= 5.0)
            out.append(f"| {label(k[2], k[3])} | {k[3]} | {input_class(k[2], k[3], run_set)} | {' | '.join(cells)} | {len(ok)} / {len(fl)} / {len(na)} | {fmt(med([f(r['median_um']) for r in scored]))} | {fmt(med([f(r['median_um']) for r in ok]))} | {within} of {len(scored)} | {fmt(med([f(r['wall_s']) for r in g if r['status'] != 'not_applicable']))} | {fmt(max([f(r['peak_rss_mb']) for r in g if r['status'] != 'not_applicable'] + [0]) / 1000)} |")
        out.append("")

beats("set1", [k for k in groups if k[0] == "set1" and k[4] == "none"], ["crc_P2", "crc_P5"])
out.append("")

out.append("## Set 2: 75 hand-aligned lung sections, p90 distance (um) to the hand-made transform, one unit per section\n")
for start in ("A", "B"):
    ks = sorted(k for k in groups if k[0] == "set2" and k[1] == start and k[4] == "none")
    if not ks:
        continue
    out.append(f"### start {start} ({'as shipped' if start == 'A' else 'pre-oriented from the hand-made transform plus a fixed perturbation'})\n")
    out.append("| tool | setting | input class | n sections | ran | failed | NA | within 5 um (of all scorable) | median of p90, all in denominator | median of p90, finished only | wall s (median) | peak GB (max) |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for k in ks:
        g = groups[k]
        ok, fl, na, scored = stat(g)
        within = sum(1 for r in ok if f(r["p90_um"]) <= 5.0)
        out.append(f"| {k[2]} | {k[3]} | {input_class(k[2], k[3], 'set2')} | {len(g)} | {len(ok)} | {len(fl)} | {len(na)} | {within} of {len(scored)} | {fmt(med([f(r['p90_um']) for r in scored]))} | {fmt(med([f(r['p90_um']) for r in ok]))} | {fmt(med([f(r['wall_s']) for r in scored]))} | {fmt(max([f(r['peak_rss_mb']) for r in scored] + [0]) / 1000)} |")
    out.append("")
    out.append(f"#### per dataset, within 5 um of the hand-made transform / sections scored (start {start})\n")
    datasets = sorted({r["set"] for k in ks for r in groups[k]})
    out.append("| tool | setting | " + " | ".join(datasets) + " | all |")
    out.append("|---|---|" + "---|" * (len(datasets) + 1))
    for k in ks:
        g = groups[k]
        cells = []
        for d in datasets:
            ok, fl, na, scored = stat([r for r in g if r["set"] == d])
            cells.append(f"{sum(1 for r in ok if f(r['p90_um']) <= 5.0)}/{len(scored)}" if scored else "NA")
        ok, fl, na, scored = stat(g)
        cells.append(f"{sum(1 for r in ok if f(r['p90_um']) <= 5.0)}/{len(scored)}")
        out.append(f"| {k[2]} | {k[3]} | " + " | ".join(cells) + " |")
    out.append("")

pl = sorted(k for k in groups if k[4] != "none" and not (k[0] == "set3h" and k[2] == "tissuetie"))
if pl:
    out.append("## Set 3: planted transforms on 10 Xenium tissues (8 in the first set plus the two tonsil sections; one section each; n is in each cell), p90 distance (um) to the planted truth, one unit per section\n")
    out.append("The planted transform is applied to the layer on top of the shipped frame for every image tool (start B, pre-oriented). TissueTie and histoalign run under start A (nothing supplied; histoalign's planted rows are described below). TissueTie: a bundle with transformed cell and nucleus coordinates and the transformed morphology image at 2 um/px, the native H&E as `--image`. Cells are within 5 um / sections scored, then the median p90. The truth is exact; the base frame is the shipped matrix, so values below its own error are not meaningful.\n")
    out.append("Coverage: on the two tonsil sections every tool listed was run on all nine transforms. On the eight other tissues TissueTie was run on all nine; the other tools were cut by the owner to three of nine transforms (rot180, flip, offset10pct, which moves the layer by 10 percent of the image width, 0.9 to 1.3 mm on the tonsil sections, not 100 um), because the cluster queue could not drain the rest; empty cells are \"not run\" for that reason, not failures.\n")
    out.append("histoalign takes the Xenium polygons and the full-resolution H&E, not a prepared layer image, so its planted rows (tonsil sections only) transform the H&E instead: a transformed copy of the native H&E (same pixel size, pyramid and OME metadata, white fill outside the source) is written for each transform, the untouched Xenium bundle is given, the truth is the planted transform applied to the reference placement, and the copy is deleted after the run. The setting is histoalign as shipped; histoalign has no option for a starting orientation or an initial transform on the command line (it searches the mirror flip and fits any rotation itself), so there is no second \"with its documented option\" row.\n")
    names = sorted({k[4] for k in pl})
    toolsets = sorted({(k[2], k[3], k[1]) for k in pl})
    grid = {}
    errs = {}

    def cell(g):
        ok, fl, na, scored = stat(g)
        if not g:
            return "not run"
        if not scored:
            return "NA"
        within = sum(1 for r in ok if f(r["p90_um"]) <= 5.0)
        for r in fl:
            errs.setdefault((r.get("error") or "").strip(), 0)
            errs[(r.get("error") or "").strip()] += 1
        if not ok:
            return f"tool error ({len(fl)} of {len(fl)})"
        txt = f"{within}/{len(scored)} within 5 um, median p90 {fmt(med([f(r['p90_um']) for r in ok]))}"
        return txt + (f"; {len(fl)} tool error" if fl else "")

    for t, s_, st_ in toolsets:
        secs = {r["section"] for k in pl if k[2] == t and k[3] == s_ and k[1] == st_ for r in groups[k]}
        gn = [r for k in groups if k[4] == "none" and k[2] == t and k[3] == s_ and k[1] == st_ and k[0] in ("xen1", "xen2") for r in groups[k] if r["section"] in secs]
        grid[(t, s_, st_, "none")] = cell(gn)
        for n in names:
            g = [r for k in pl if k[2] == t and k[3] == s_ and k[1] == st_ and k[4] == n for r in groups[k]]
            grid[(t, s_, st_, n)] = cell(g)
    names = ["none"] + names
    names = [n for n in names if any(grid[(t, s_, st_, n)] not in ("not run", "NA") for t, s_, st_ in toolsets)]
    out.append("| tool | setting | start | input class | " + " | ".join(names) + " |")
    out.append("|---|---|---|---|" + "---|" * len(names))
    for t, s_, st_ in toolsets:
        out.append(f"| {label(t, s_)} | {s_} | {st_} | {input_class(t, s_, 'set3')} | " + " | ".join(grid[(t, s_, st_, n)] for n in names) + " |")
    out.append("")
    out.append("The first column, none, is the same tool on the same sections and under the same start condition with no planted transform (the priority-1 Xenium runs); a tool that already misses a section there is measuring the section in the planted cells, not its handling of orientation or offset. A run that stops with a tool error is counted as not within 5 um, left out of the median p90 and not scored at the starting error." )
    if errs:
        out.append("Tool errors seen in this table: " + "; ".join(f'"{e[:160]}" ({c})' for e, c in sorted(errs.items(), key=lambda x: -x[1])) + ".")
    out.append("")


XEN = {"xen1": "priority 1", "xen2": "priority 2"}
for run_set_ in ("xen1", "xen2"):
    ks_all = [k for k in groups if k[0] == run_set_ and k[4] == "none"]
    if not ks_all:
        continue
    secs = sorted({r["section"] for k in ks_all for r in groups[k]})
    out.append(f"## Xenium sets ({XEN[run_set_]}): p90 (um) of layer points against the vendor Explorer matrix, one unit per section\n")
    out.append("The reference here is 10x's shipped Explorer matrix, itself a hand-fitted affine with its own error. A smaller number means the tool lands closer to the shipped matrix, not that it is more accurate; differences below the matrix's own error cannot rank tools. The claim these tables support is the 'within 5 um' count and the gross failures (a section placed millimetres away), which are real whatever the reference. No dev pair is in these sets (the four development pairs are crc_P1, zenodo_20199229_cosmx_S1, the first consecutive-section pair of zenodo_20199229, and hd_Human_Colon_Cancer_P1; none of the last three has a Xenium image pair here).\n")

    for start in ("A", "B"):
        ks = sorted(k for k in ks_all if k[1] == start)
        if not ks:
            continue
        out.append(f"### {run_set_}, start {start} ({'as shipped' if start == 'A' else 'pre-oriented'})\n")
        out.append("| tool | setting | input class | n | ran | failed | NA | within 5 um | median p90, failures in denominator | median p90, finished only | wall s (median) | peak GB (max) |")
        out.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
        for k in ks:
            g = groups[k]
            ok, fl, na, scored = stat(g)
            within = sum(1 for r in ok if f(r["p90_um"]) <= 5.0)
            out.append(f"| {label(k[2], k[3])} | {k[3]} | {input_class(k[2], k[3], run_set_)} | {len(g)} | {len(ok)} | {len(fl)} | {len(na)} | {within} of {len(scored)} | {fmt(med([f(r['p90_um']) for r in scored]))} | {fmt(med([f(r['p90_um']) for r in ok]))} | {fmt(med([f(r['wall_s']) for r in scored]))} | {fmt(max([f(r['peak_rss_mb']) for r in scored] + [0]) / 1000)} |")
        out.append("")
        out.append(f"#### per section p90 (um) ({run_set_}, start {start}); failed runs shown as value (F), NA as NA, not run as -\n")
        out.append("| tool | setting | " + " | ".join(f"{x} ({TISSUE.get(x, '')}, Xenium)" for x in secs) + " |")
        out.append("|---|---|" + "---|" * len(secs))
        for k in ks:
            by = {r["section"]: r for r in groups[k]}
            cells = []
            for x in secs:
                r = by.get(x)
                if r is None:
                    cells.append("-")
                elif r["status"] == "not_applicable":
                    cells.append("NA")
                else:
                    t = ""
                    m = re.search(r"tier (\w+)$", r.get("notes", "") or "")
                    if m and k[2] == "tissuetie":
                        t = f" [{m.group(1)}]"
                    cells.append(fmt(f(r["p90_um"])) + (" (F)" if r["status"] == "failed" else "") + t)
            out.append(f"| {label(k[2], k[3])} | {k[3]} | " + " | ".join(cells) + " |")
        out.append("")
    beats(run_set_, ks_all, secs)

lg = sorted(k for k in groups if k[0] == "lung19" and k[4] == "none")
if lg:
    ind = {}
    if PLACEMENT:
        for r in csv.DictReader(open(PLACEMENT), delimiter="\t"):
            if r.get("independent_placement") == "True":
                ind[f"{r['set']}__{r['section']}"] = r
    out.append("## In-house lung sections, not a benchmark: 19 sections with an independent placement, p90 (um) of layer points against the hand-made transform\n")
    out.append("The hand-made transform is the reference placement for these sections; the sections are in-house and the comparison is not a benchmark. histoalign applies only where a layer ships nucleus polygons and a morphology image, brightfield and spot layers are NA for it. TissueTie numbers are copied from results/measurement_calibration/placement_rerun.tsv (column p90_um, with tool_tier and tool_source), a different run from the comparator runs and not rerun here.\n")
    ids = sorted({r["section"] for k in lg for r in groups[k]})
    for start in ("A", "B"):
        ks = [k for k in lg if k[1] == start]
        if not ks:
            continue
        out.append(f"### start {start}\n")
        out.append("| section | TissueTie p90 (placement_rerun.tsv) | TissueTie tier, source | " + " | ".join(f"{k[2]}/{k[3]}" for k in ks) + " |")
        out.append("|---|---|---|" + "---|" * len(ks))
        for x in ids:
            t = ind.get(x)
            tcell = fmt(f(t["p90_um"])) if t else "-"
            tmeta = f"{t['tool_tier']}, {t['tool_source']}" if t else "-"
            cells = []
            for k in ks:
                r = {y["section"]: y for y in groups[k]}.get(x)
                if r is None:
                    cells.append("-")
                elif r["status"] == "not_applicable":
                    cells.append("NA")
                else:
                    cells.append(fmt(f(r["p90_um"])) + (" (F)" if r["status"] == "failed" else ""))
            out.append(f"| {x} | {tcell} | {tmeta} | " + " | ".join(cells) + " |")
        out.append("")
        out.append(f"#### summary (start {start}), within 5 um / scored, failures in denominator\n")
        out.append("| tool | setting | ran | failed | NA | within 5 um | median p90, all scored | median p90, finished only |")
        out.append("|---|---|---|---|---|---|---|---|")
        for k in ks:
            ok, fl, na, scored = stat(groups[k])
            within = sum(1 for r in ok if f(r["p90_um"]) <= 5.0)
            out.append(f"| {k[2]} | {k[3]} | {len(ok)} | {len(fl)} | {len(na)} | {within} of {len(scored)} | {fmt(med([f(r['p90_um']) for r in scored]))} | {fmt(med([f(r['p90_um']) for r in ok]))} |")
        tv = [f(t["p90_um"]) for t in ind.values()]
        if tv:
            out.append(f"| tissuetie (placement_rerun.tsv) | as in that file | {len(tv)} | 0 | 0 | {sum(1 for v in tv if v <= 5.0)} of {len(tv)} | {fmt(med(tv))} | {fmt(med(tv))} |")
        out.append("")

open(dst, "w").write("\n".join(out))

