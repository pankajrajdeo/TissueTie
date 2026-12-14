import csv, glob, json, math, os, re, statistics, sys
from collections import defaultdict
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import eligibility as EL

indep_dir, old_tsv, sections_tsv, dst_md, dst_tsv, projective_json = sys.argv[1:7]
DEV = {"crc_P1"}
CORRECT_P90_UM = 5.0
GROSS_UM = 28.0
HEAD = ("10x shipped", "histoalign/default/A", "tissuetie/c7f2df43/A")
AFFINE_ONLY = {"palom": "scored through its coarse affine only; the block-wise phase-correlation stage is not scored", "accredit": "scored through its global affine M_full only; the B-spline field is not scored"}


def num(v):
    return None if v in ("", None) else float(v)


old = {}
for r in csv.DictReader(open(old_tsv), delimiter="\t"):
    old[(r["section"], r["label"])] = {"n_read": int(r["n_read"]), "p50_um": num(r["p50_um"]), "p90_um": num(r["p90_um"]), "n_windows": int(r["n_windows"])}
new, mapping = {}, {}
for p in sorted(glob.glob(indep_dir + "/*_indep.json")):
    for r in json.load(open(p)):
        new[(r["section"], r["label"])] = {"n_read": r["n_read"], "p50_um": r["p50_um"], "p90_um": r["p90_um"], "n_windows": r["n_windows"]}
        mapping[(r["section"], r["label"])] = r.get("mapping")
secs = sorted({s for s, _ in new})
scored = [s for s in secs if s not in DEV]
labels = sorted({l for _, l in new if "/common/" not in l and not l.startswith("10x shipped")})
sec_rows = list(csv.DictReader(open(sections_tsv), delimiter="\t"))
res = {(x["tool"], x["setting"], x["start"], x["section"]): x for x in sec_rows if x["planted"] == "none" and x["run_set"] in ("set1", "xen1")}


def fmt(v):
    if v is None:
        return "-"
    return "%.2f" % v if v < 10 else "%.0f" % v


def cell(r):
    if r is None:
        return "-"
    return f"{fmt(r['p50_um'])} / {fmt(r['p90_um'])} ({r['n_read']})" if r["n_read"] >= EL.MIN_WINDOWS else f"not read ({r['n_read']})"


out, tsv = [], []
out.append("## Independent nucleus score under the nuclei-consensus scorer, with the nuclei-median scorer beside it\n")
out.append("The first-contact placements (every tool at start A, TissueTie 7f2df43 also at start B, crc sections with the 76f41ae record) were rescored from their stored outputs under the nuclei-consensus scorer. "
           "The thresholds (1.5 um half disagreement, 0.75 half-share floor, 1.25 uniqueness ratio, 72 um selection margin, 64 null displacements, 15 pairs, 1.5 matched-share ratio) were frozen at commit 957b287 before any real section was rescored; none was changed after the rescoring. "
           "Differences between the two scorers come from four things together and are not separated here: the 60 windows are now frozen, spatially stratified and chosen without the vendor matrix's accuracy (only its coverage, with a 50 um margin); the H&E nucleus centroids are area-weighted with an explicit pixel origin; the 10x nucleus centroids are polygon area centroids grouped by cell_id and label_id; and the read rules are the controlled ones. "
           "The previous table (independent_nucleus_score.tsv, nuclei-median) is kept as it was and is the 'previous' column below. The controls the scorer had to pass first are in scorer_controls_nuclei-median.json (157 of 373 pass) and scorer_controls_nuclei-consensus.json (all pass, with four geometry checks added for the centroids and the homography).\n")

out.append("### Windows read per section: shipped matrix and the headline placements, previous scorer against the consensus scorer\n")
out.append("Cells are windows read of 60 (previous) then windows read of 60 (consensus). The consensus windows are not the previous windows, so the count is a change of rule and of window set together; the per-window table `independent_nucleus_windows.tsv` carries which rule drops each window.\n")
out.append("| section | " + " | ".join(HEAD) + " |")
out.append("|---|" + "---|" * len(HEAD))
under = defaultdict(lambda: [0, 0])
for s in secs:
    cells = []
    for l in HEAD:
        a, b = old.get((s, l)), new.get((s, l))
        cells.append(f"{a['n_read'] if a else '-'} then {b['n_read'] if b else '-'}")
        if s not in DEV:
            if a:
                under[l][0] += a["n_read"] < EL.MIN_WINDOWS
            if b:
                under[l][1] += b["n_read"] < EL.MIN_WINDOWS
    out.append(f"| {s}{' (dev pair)' if s in DEV else ''} | " + " | ".join(cells) + " |")
out.append("")
out.append("Sections of the 16 scored with fewer than 15 windows read: " + "; ".join(f"{l}: {under[l][0]} previous, {under[l][1]} consensus" for l in HEAD) + ".\n")
sh_old = [old[(s, "10x shipped")]["n_read"] for s in scored if (s, "10x shipped") in old]
sh_new = [new[(s, "10x shipped")]["n_read"] for s in scored if (s, "10x shipped") in new]
out.append(f"Shipped matrix windows read, median over the scored sections: {statistics.median(sh_old):.0f} previous, {statistics.median(sh_new):.0f} consensus; total {sum(sh_old)} previous, {sum(sh_new)} consensus of {60 * len(sh_new)}.\n")

wtsv = []
for p in sorted(glob.glob(indep_dir + "/*_windows.tsv")):
    wtsv.append(list(csv.DictReader(open(p), delimiter="\t")))
fail = defaultdict(lambda: [0, 0, 0, 0, 0, 0])
for rows in wtsv:
    for r in rows:
        if r["label"] != "10x shipped" or r["section"] in DEV:
            continue
        f = fail[r["section"]]
        f[0] += 1
        f[1] += r["read"] == "True"
        f[2] += r["enough"] == "False"
        f[3] += r["ratio_ok"] == "False"
        f[4] += r["unique_ok"] == "False"
        f[5] += r["halves_ok"] == "False"
if fail:
    out.append("### Which rule drops the shipped matrix's windows (consensus windows, scored sections)\n")
    out.append("A window can fail more than one rule. 'few pairs' is under 15 mutual pairs; 'ratio' is matched share under 1.5 times the mean of the four 20 um copies (the previous rule, on the new null selection); 'unique' is share under 1.25 times the largest of 64 displaced copies; 'halves' is the two halves of the window disagreeing by more than 1.5 um or the weaker half matching under 0.75 of the better half.\n")
    out.append("| section | windows | read | few pairs | ratio | unique | halves |")
    out.append("|---|---|---|---|---|---|---|")
    tot = [0] * 6
    for s in scored:
        if s in fail:
            f = fail[s]
            out.append(f"| {s} | " + " | ".join(str(x) for x in f) + " |")
            tot = [a + b for a, b in zip(tot, f)]
    out.append("| all | " + " | ".join(str(x) for x in tot) + " |")
    out.append("")

out.append("### Per tool and setting: median over its own readable sections of the per-section p50 / p90 (um), previous scorer then consensus scorer\n")
out.append("Rows are over each row's own sections with at least 15 readable windows (so rows with different counts are not comparable with one another); the last column says which stage of a non-rigid tool is scored. 'sampled surrogate' means the placement of every nucleus was rebuilt from the 20,000 sampled mapped points (an affine plus the mean residual of the 8 nearest); 'exact' is the tool's matrix or record applied to every nucleus.\n")
out.append("| tool / setting / start | previous: sections read, median p50 / p90 | consensus: sections read, median p50 / p90 | consensus median windows read | placement | note |")
out.append("|---|---|---|---|---|---|")


def own(d, l):
    p50 = [d[(s, l)]["p50_um"] for s in scored if EL.readable(d.get((s, l)))]
    p90 = [d[(s, l)]["p90_um"] for s in scored if EL.readable(d.get((s, l)))]
    return len(p50), (statistics.median(p50) if p50 else None), (statistics.median(p90) if p90 else None)


for l in ["10x shipped"] + labels:
    if l == "10x shipped" and False:
        continue
    if l != "10x shipped" and l not in labels:
        continue
    a, b = own(old, l), own(new, l)
    nr = [new[(s, l)]["n_read"] for s in scored if (s, l) in new]
    maps = {mapping.get((s, l)) for s in scored if mapping.get((s, l))}
    tool = l.split("/")[0]
    out.append(f"| {l} | {a[0]}, {fmt(a[1])} / {fmt(a[2])} | {b[0]}, {fmt(b[1])} / {fmt(b[2])} | {fmt(statistics.median(nr)) if nr else '-'} | {'/'.join(sorted(maps)) or '-'} | {AFFINE_ONLY.get(tool, '')} |")
    tsv.append({"label": l, "previous_sections": a[0], "previous_p50": a[1], "previous_p90": a[2], "consensus_sections": b[0], "consensus_p50": b[1], "consensus_p90": b[2], "placement": "/".join(sorted(maps)), "median_windows_read": statistics.median(nr) if nr else None})
out.append("")

head = [l for l in HEAD if any((s, l) in new for s in scored)]
rows_old = {k: v for k, v in old.items()}
out.append("### Headline placements on common sections (median p50 / p90, um)\n")
out.append("| scorer | rule | " + " | ".join(head) + " |")
out.append("|---|---|" + "---|" * len(head))
for name, d in (("previous", rows_old), ("consensus", new)):
    for ln in EL.sensitivity_lines(d, head, scored):
        a, b = ln.split(" | ", 1)
        out.append(f"| {name} | {a} | {b} |")
out.append("")

out.append("### The 10x landmarks: each placement's error at the eight keypoints beside what each scorer reads (crc_P1 development pair, crc_P2, crc_P5)\n")
out.append("Keypoint error is the median over the section's 10x keypoints (8 to 26 points) of the distance from the tool's placed keypoint to the keypoint's H&E position; the keypoints are human placed and carry their own error, so they are a coarse check. 'agree' means the scorer and the keypoints say the same thing: a placement within 5 um at the keypoints and read by the scorer with p50 within 5 um, or a placement over 28 um off at the keypoints and not read. Between those, 'between' is neither.\n")
out.append("| section | placement | keypoint median error (um) | previous scorer p50 / p90 (windows) | consensus scorer p50 / p90 (windows) | previous agrees | consensus agrees |")
out.append("|---|---|---|---|---|---|---|")
agree = {"previous": defaultdict(int), "consensus": defaultdict(int)}
diffs = {"previous": [], "consensus": []}
for s in ("crc_P1", "crc_P2", "crc_P5"):
    for l in labels:
        tool, setting, st = l.split("/")
        x = res.get((tool, setting, st, s))
        if x is None or x["status"] != "ok":
            continue
        kp = num(x["median_um"])
        if kp is None:
            continue
        verdicts = {}
        for name, d in (("previous", old), ("consensus", new)):
            r = d.get((s, l))
            read = r is not None and r["n_read"] >= EL.MIN_WINDOWS
            if kp <= CORRECT_P90_UM:
                v = "yes" if read and r["p50_um"] <= CORRECT_P90_UM else "no"
            elif kp > GROSS_UM:
                v = "yes" if not read else "no"
            else:
                v = "between"
            verdicts[name] = v
            agree[name][v] += 1
            if read and kp <= GROSS_UM:
                diffs[name].append(abs(r["p50_um"] - kp))
        out.append(f"| {s} | {l} | {fmt(kp)} | {cell(old.get((s, l)))} | {cell(new.get((s, l)))} | {verdicts['previous']} | {verdicts['consensus']} |")
out.append("")
out.append("| scorer | agrees | disagrees | between | median |scorer p50 - keypoint error| over read placements under 28 um (um), n |")
out.append("|---|---|---|---|---|")
for name in ("previous", "consensus"):
    a = agree[name]
    d = diffs[name]
    out.append(f"| {name} | {a['yes']} | {a['no']} | {a['between']} | {fmt(statistics.median(d)) if d else '-'}, {len(d)} |")
out.append("")

import tier_floors as TF
tt = {(x["section"], x["start"]): x for x in sec_rows if x["tool"] == "tissuetie" and x["setting"] == "c7f2df43" and x["planted"] == "none" and x["run_set"] in ("set1", "xen1")}


def tier_of(x):
    m = re.search(r"tier (\w+)$", x.get("notes", "") or "")
    return m.group(1) if m else "pending"


out.append("### Yield, false certification and false refusal: TissueTie 7f2df43 (first contact), prespecified floors\n")
out.append(TF.DEFINITION + " The 16 scored sections are the unit (crc_P1, the development pair, is left out); the final run pools every technology, here there is one (Xenium and the 10x landmark pairs).\n")
out.append(TF.HEADER)
out.append(TF.RULE)
for name, d in (("consensus", new), ("previous", old)):
    for st in ("A", "B"):
        tiers = {s_: tier_of(x) for (s_, st_), x in tt.items() if st_ == st}
        c = TF.evaluate(scored, {s_: d.get((s_, f"tissuetie/c7f2df43/{st}")) for s_ in scored}, {s_: d.get((s_, "10x shipped")) for s_ in scored}, tiers)
        out.append(TF.row(f"{name} scorer, start {st}", c))
        if c["false_cert_sections"]:
            out.append(f"| {name} start {st}: false certifications | " + ", ".join(c["false_cert_sections"]) + " | | | | | | |")
        if c["false_refusal_sections"]:
            out.append(f"| {name} start {st}: false refusals | " + ", ".join(c["false_refusal_sections"]) + " | | | | | | |")
out.append("")
out.append("Share of eligible sections with an independent p90 of at most 5 um, for every tool (no tool other than TissueTie certifies):\n")
out.append("| tool / setting / start | previous: p90 at most 5 um / eligible | consensus: p90 at most 5 um / eligible |")
out.append("|---|---|---|")
for l in labels:
    cells = []
    for d in (old, new):
        elig = [s for s in scored if EL.readable(d.get((s, "10x shipped")))]
        ok = sum(1 for s in elig if EL.readable(d.get((s, l))) and d[(s, l)]["p90_um"] <= CORRECT_P90_UM)
        cells.append(f"{ok} / {len(elig)}")
    out.append(f"| {l} | " + " | ".join(cells) + " |")
out.append("")


out.append("### Paired within-section comparison on the same windows: TissueTie 7f2df43 (start A) against histoalign\n")
out.append("Each window has a stored id (`independent_nucleus_windows.tsv`) and the windows are the same for every tool, so the two placements are compared window by window on the windows both read. The difference is TissueTie minus histoalign window vector length (um); negative means TissueTie's window is closer to the H&E nuclei. Windows are not independent samples (neighbouring windows share a section's error), so the section is the unit and the counts below are descriptive.\n")
out.append("| section | windows read by both | median difference (um) | TissueTie lower | histoalign lower | tied within 0.1 um |")
out.append("|---|---|---|---|---|---|")
wv = defaultdict(dict)
for rows in wtsv:
    for r in rows:
        if r["label"] in ("tissuetie/c7f2df43/A", "histoalign/default/A") and r["read"] == "True":
            wv[(r["section"], r["window_id"])][r["label"]] = float(r["vector_um"])
per = defaultdict(list)
for (sct, wid), v in wv.items():
    if len(v) == 2 and sct not in DEV:
        per[sct].append(v["tissuetie/c7f2df43/A"] - v["histoalign/default/A"])
sec_med = []
for sct in scored:
    dd = per.get(sct, [])
    if not dd:
        continue
    sec_med.append(statistics.median(dd))
    out.append(f"| {sct} | {len(dd)} | {statistics.median(dd):+.2f} | {sum(1 for x in dd if x < -0.1)} | {sum(1 for x in dd if x > 0.1)} | {sum(1 for x in dd if abs(x) <= 0.1)} |")
if sec_med:
    out.append(f"\nOver {len(sec_med)} sections the median of the per-section median differences is {statistics.median(sec_med):+.2f} um; TissueTie is lower in {sum(1 for x in sec_med if x < 0)} sections and histoalign in {sum(1 for x in sec_med if x > 0)}.\n")

d = json.load(open(projective_json))
prow = d["rows"]
out.append("### PHARAOH with its full homography\n")
out.append("PHARAOH's result is a 3x3 homography. The earlier tables applied only its first two rows (an affine) and dropped the projective row, which moves a point 4000 um from the origin by 2.7 to 391 um in these results. The runner, the planted-transform chain and the independent scorer now apply the full 3x3. "
           "The tables below keep the stored affine-only numbers beside the full-homography numbers; they were recomputed from the stored `matrix_um` and the stored points and truth, not by rerunning the tool. "
           f"{len(prow)} stored PHARAOH results carry a projective row (all {len(prow)} are here: unplanted start A and B on xen1 and xen2, and the layer-side planted tonsil runs); {d['not_rescored']} were not rescorable. Medians and p90 are over the run's landmark or sample points (um).\n")
out.append("| run | planted | start | affine only: median / p90 | full homography: median / p90 | largest displacement from the projective row (um) |")
out.append("|---|---|---|---|---|---|")
for r in prow:
    out.append(f"| {r['run']} | {r['planted']} | {r['start']} | {fmt(r['median_affine_only_um'])} / {fmt(r['p90_affine_only_um'])} | {fmt(r['median_full_um'])} / {fmt(r['p90_full_um'])} | {fmt(r['max_homography_term_um'])} |")
out.append("")
for nm in ("A", "B"):
    sub = [r for r in prow if r["planted"] == "none" and r["start"] == nm]
    if sub:
        w_old = sum(1 for r in sub if r["median_affine_only_um"] <= 5.0)
        w_new = sum(1 for r in sub if r["median_full_um"] <= 5.0)
        out.append(f"Unplanted start {nm}: {len(sub)} projective results; median error within 5 um: {w_old} affine-only, {w_new} full homography.")
out.append("")
out.append("The independent nucleus score for PHARAOH above already uses the full homography (the placement column says exact). The planted PHARAOH rows in the planted-transform table and the xen1/xen2 PHARAOH rows in the Xenium tables are the affine-only numbers and stay as they were.\n")

out.append("### Time and memory on matched sections\n")
out.append("Matched cohort: the Xenium sections (priority 1 and 2, start A, no planting) where histoalign, TissueTie 7f2df43 and the tool in the row all finished; each row gives the tool's median wall time and median peak memory (the sum of resident memory over the tool's whole process group, sampled every 0.5 s, so child processes count) on those sections, and the two reference tools' medians on the same sections. "
           "Eight cores and 32 GB for every job, CPU only. The node and CPU model were not recorded in these first-contact results (the runner records `host` and `cpu_model` from now on), so hardware is matched only to the extent that every job ran on this cluster's normal queue; the same-node cohort in the final run removes that difference. Input class is the one in the Xenium tables (common files, or native files where the setting says native).\n")
xr = {(x["tool"], x["setting"], x["section"]): x for x in sec_rows if x["planted"] == "none" and x["start"] == "A" and x["run_set"] in ("xen1", "xen2") and x["status"] == "ok"}
ha = {sct for (t, st, sct) in xr if t == "histoalign" and st == "default"}
ttw = {sct for (t, st, sct) in xr if t == "tissuetie" and st == "c7f2df43"}
base = ha & ttw
out.append("| tool / setting | matched sections | tool wall s | tool peak GB | histoalign wall s | histoalign peak GB | TissueTie 7f2df43 wall s | TissueTie 7f2df43 peak GB |")
out.append("|---|---|---|---|---|---|---|---|")


def medv(items, key):
    v = [float(x[key]) for x in items if x.get(key) not in ("", None)]
    return statistics.median(v) if v else None


for (t, st) in sorted({(t, st) for (t, st, _) in xr}):
    keep = sorted(sct for sct in base if (t, st, sct) in xr)
    if not keep:
        continue
    g = [xr[(t, st, sct)] for sct in keep]
    h = [xr[("histoalign", "default", sct)] for sct in keep]
    tt_ = [xr[("tissuetie", "c7f2df43", sct)] for sct in keep]
    out.append(f"| {t}/{st} | {len(keep)} | {fmt(medv(g, 'wall_s'))} | {fmt((medv(g, 'peak_rss_mb') or 0) / 1000)} | {fmt(medv(h, 'wall_s'))} | {fmt((medv(h, 'peak_rss_mb') or 0) / 1000)} | {fmt(medv(tt_, 'wall_s'))} | {fmt((medv(tt_, 'peak_rss_mb') or 0) / 1000)} |")
out.append("")
hp = [x for x in sec_rows if x["tool"] == "histoalign" and x["planted"] != "none" and x["status"] == "ok"]
if hp:
    pl = []
    for x in hp:
        m = re.search(r"transformed \((\w+)\) in (\d+) s", x.get("notes", "") or "")
        if m and "(included in the wall time)" in x["notes"]:
            pl.append((float(x["wall_s"]), float(m.group(2))))
    if pl:
        out.append(f"histoalign's planted-transform runs include the time to write the transformed H&E copy in `wall_s`: {len(pl)} stored runs, median wall {statistics.median(a for a, _ in pl):.0f} s of which a median {statistics.median(b for _, b in pl):.0f} s is planting; the adapter now records that time as `prep_s` and the runner takes it out of `wall_s`. The cost tables above use unplanted runs, which have no planting time.\n")

open(dst_md, "w").write("\n".join(out))
with open(dst_tsv, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(tsv[0].keys()), delimiter="\t")
    w.writeheader()
    w.writerows(tsv)
with open(os.path.join(os.path.dirname(dst_tsv), "independent_nucleus_score_consensus.tsv"), "w", newline="") as f:
    w = csv.writer(f, delimiter="\t")
    w.writerow(["section", "label", "previous_n_read", "previous_p50_um", "previous_p90_um", "consensus_n_read", "consensus_p50_um", "consensus_p90_um", "placement"])
    for (sct, l) in sorted(new):
        o = old.get((sct, l)) or {}
        n = new[(sct, l)]
        w.writerow([sct, l, o.get("n_read", ""), o.get("p50_um", ""), o.get("p90_um", ""), n["n_read"], n["p50_um"], n["p90_um"], mapping.get((sct, l)) or ""])
with open(os.path.join(os.path.dirname(dst_tsv), "independent_nucleus_windows.tsv"), "w", newline="") as f:
    cols = ["section", "label", "window_id", "read", "vector_um", "pairs", "share", "null_share", "worst_null_share", "half_spread_um", "half_share_floor", "enough", "ratio_ok", "unique_ok", "halves_ok"]
    w = csv.writer(f, delimiter="\t")
    w.writerow(cols)
    for rows in wtsv:
        for r in rows:
            w.writerow([r[c] for c in cols])
print("\n".join(out))
