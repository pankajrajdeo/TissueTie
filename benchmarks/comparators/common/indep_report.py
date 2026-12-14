import csv, glob, json, re, sys
from collections import defaultdict
import numpy as np

indep_dir, sections_tsv, dst = sys.argv[1], sys.argv[2], sys.argv[3]
rows = []
for p in sorted(glob.glob(indep_dir + "/*_indep.json")):
    rows += json.load(open(p))
secs = sorted({r["section"] for r in rows})
DEV = {"crc_P1"}
by = defaultdict(dict)
for r in rows:
    by[r["label"]][r["section"]] = r

sec_rows = list(csv.DictReader(open(sections_tsv), delimiter="\t"))
tt = {}
for x in sec_rows:
    if x["tool"] == "tissuetie" and x["setting"] == "c7f2df43" and x["planted"] == "none":
        tt[(x["section"], x["start"])] = x


def fmt(v):
    if v is None:
        return "-"
    return "%.2f" % v if v < 10 else "%.0f" % v


def med(v):
    v = [a for a in v if a is not None]
    return float(np.median(v)) if v else None


out = []
out.append("## Same-section Xenium: independent nucleus score (primary accuracy table)\n")
out.append("This is tool-independent physical truth: a DAPI nucleus and its H&E nucleus are the same object. Differences under about 0.5 um between tools are not ranked (the segmenter's centroid bias and the matching noise are of that order: the shipped matrix itself reads 0.4 to 1.2 um), and the tonsil rows cannot rank tools (few separable nuclei are read there). The table of 'within 5 um of the shipped matrix' further down is the secondary table; it counts gross failures, which this score shows only as 'not read' (see the outcome table below).\n")
out.append("Per section, 60 windows of 160 um on a fixed lattice over the tissue (the same windows for every tool; the lattice is built from the H&E tissue mask and the shipped placement's nucleus count, and 60 are taken at even spacing). "
           "H&E nuclei are segmented in each window with InstanSeg `brightfield_nuclei` (`instanseg-torch` 0.1.2, code Apache-2.0; the weights' licence is not stated on the repository page, the model index says Apache-2.0; evaluation only, a person confirms the licence before publication; resampled by the package to the model's pixel size from the H&E's 0.2738 um/px). "
           "10x nucleus centroids (mean of `nucleus_boundaries.parquet` vertices) are placed with each tool's result; per window the placed centroids are matched to their mutual nearest segmented nucleus within 6 um and the median vector is re-estimated up to four times (each pass shifts the placed centroids by the previous median) so that a displacement beyond the first pass is still read. "
           "The per-window score is the length of that median vector (systematic error; random detection noise averages inside a window). A window is 'not read' if it has under 15 pairs, or if its matched share is under 1.5 times the mean matched share of four copies displaced by 20 um. "
           "For tools whose result is a matrix the matrix is applied to all nucleus centroids; for tools that kept only the 20,000 sampled cell centroids (non-rigid tools, TissueTie) an affine is fitted to that sample and the residual displacement of the nearest eight sample points is added; sets where only the 8 keypoints were kept (set 1) score matrix tools and TissueTie's affine records only. "
           "No import of `tissuetie`. Start A for every tool; TissueTie also under start B.\n")
out.append("Control on crc_P1 (development pair): the shipped matrix reads close to its landmark fit, and a copy shifted by 5 um reads about 5 um, as it should (see the first table rows below).\n")

labels = sorted(l for l in by if "/common/" not in l)
main = [l for l in labels if not l.startswith("10x shipped") or l == "10x shipped"]
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eligibility as EL
rows_by_label = {(r["section"], r["label"]): r for r in rows}
out.append("### Per tool and setting: median over sections of the per-section p50 and p90 (um), and windows read of 60 (median over sections)\n")
out.append("Scored sections are the 14 priority-1 Xenium sections plus crc_P2 and crc_P5; crc_P1 is the development pair and is shown apart. A tool that placed a section so far off that no window is read contributes a not-read section (count in the last column), which is not a good score.\n")
out.append("| tool / setting / start | scored sections read (of 16) | median p50 | median p90 | median windows read of 60 | sections with under 15 windows read | crc_P1 (dev): p50 / p90, windows read |")
out.append("|---|---|---|---|---|---|---|")
scored = [s for s in secs if s not in DEV]
for l in main:
    d = by[l]
    p50 = [d[s]["p50_um"] for s in scored if s in d and d[s]["n_read"] >= 15]
    p90 = [d[s]["p90_um"] for s in scored if s in d and d[s]["n_read"] >= 15]
    nr = [d[s]["n_read"] for s in scored if s in d]
    low = sum(1 for s in scored if s in d and d[s]["n_read"] < 15)
    dev = d.get("crc_P1")
    devc = f"{fmt(dev['p50_um'])} / {fmt(dev['p90_um'])}, {dev['n_read']}" if dev else "-"
    out.append(f"| {l} | {len(p50)} | {fmt(med(p50))} | {fmt(med(p90))} | {fmt(med(nr))} | {low} | {devc} |")
out.append("")
out.append("Each row's median is over that row's own sections with at least 15 readable windows, so rows with different counts are not comparable with one another. The table below compares the headline placements on the sections that all of them read.\n")
head = [l for l in ("10x shipped", "histoalign/default/A", "tissuetie/c7f2df43/A") if l in by]
out.append("### Headline placements on common sections: " + ", ".join(head) + " (median p50 / p90, um)\n")
out.append("One eligibility rule: a section counts only if every placement compared has at least 15 readable windows there; the 1 and 30 rows are sensitivity checks.\n")
out.append("| rule | " + " | ".join(head) + " |")
out.append("|---|" + "---|" * len(head))
for ln in EL.sensitivity_lines(rows_by_label, head, scored):
    a, b = ln.split(" | ", 1)
    out.append(f"| {a} | {b} |")
out.append("")
CAT = {}
ref = {}
for x in sec_rows:
    if x["planted"] == "none" and x["run_set"] in ("set1", "xen1"):
        ref[(x["tool"], x["setting"], x["start"], x["section"])] = x
out.append("### Outcome per tool and section (start A unless the label says B): R placed and read; N placed but not readable (the shipped matrix is not readable there either); U placed within 28 um of the shipped matrix but not read although the shipped matrix is readable; F ran, more than 28 um from the shipped matrix (a gross failure); X did not run (error, memory or time limit); A not applicable; - not run yet\n")
out.append("Counts are over the 16 scored sections (14 priority-1 Xenium plus crc_P2 and crc_P5) (crc_P1 is the development pair, left out). A tool that fails on half the sections shows it here, whatever its median above.\n")
out.append("| tool / setting / start | R | N | U | F | X | A | not run | per section, in the order of the section table below |")
out.append("|---|---|---|---|---|---|---|---|---|")
lab_order = [l for l in labels if l != "10x shipped" and not l.startswith("10x shipped shifted")]
for l in lab_order:
    tool, setting, st = l.split("/")
    cnt = defaultdict(int)
    seq = []
    for sct in scored:
        x = ref.get((tool, setting, st, sct))
        shipped_r = by.get("10x shipped", {}).get(sct)
        ind = by[l].get(sct)
        if x is None:
            c = "-"
        elif x["status"] == "not_applicable":
            c = "A"
        elif x["status"] == "failed":
            c = "X"
        else:
            p90 = float(x["p90_um"]) if x["p90_um"] not in ("", None) else None
            if p90 is not None and p90 > 28.0:
                c = "F"
            elif ind is not None and ind["n_read"] >= 15:
                c = "R"
            elif shipped_r is not None and shipped_r["n_read"] < 15:
                c = "N"
            else:
                c = "U"
        cnt[c] += 1
        seq.append(c)
    out.append(f"| {l} | {cnt['R']} | {cnt['N']} | {cnt['U']} | {cnt['F']} | {cnt['X']} | {cnt['A']} | {cnt['-']} | {' '.join(seq)} |")
out.append("")
out.append("Section order: " + ", ".join(scored) + ".\n")
out.append("### Per section p50 / p90 (um) and windows read of 60\n")
out.append("| tool / setting / start | " + " | ".join(secs) + " |")
out.append("|---|" + "---|" * len(secs))
for l in labels:
    d = by[l]
    cells = []
    for s in secs:
        r = d.get(s)
        cells.append("-" if r is None else (f"{fmt(r['p50_um'])} / {fmt(r['p90_um'])} ({r['n_read']})" if r["n_read"] >= 15 else f"not read ({r['n_read']})"))
    out.append(f"| {l} | " + " | ".join(cells) + " |")
out.append("")

out.append("### TissueTie 7f2df43 (first contact): tier against its own reported error and the independent score\n")
out.append("| section | start | tier | its own reported error on tissue it did not see (um) | p90 against the shipped matrix (um) | independent p50 / p90 (um), windows read | 10x shipped, independent p50 / p90 (um) |")
out.append("|---|---|---|---|---|---|---|")
for s in secs:
    for st in ("A", "B"):
        x = tt.get((s, st))
        if x is None:
            continue
        m = re.search(r"([\d.]+) um on tissue the fit did not see", x.get("notes", "") or "")
        t = re.search(r"tier (\w+)$", x.get("notes", "") or "")
        ind = by.get(f"tissuetie/c7f2df43/{st}", {}).get(s)
        ship = by.get("10x shipped", {}).get(s)
        indc = "-" if ind is None else (f"{fmt(ind['p50_um'])} / {fmt(ind['p90_um'])}, {ind['n_read']}" if ind["n_read"] >= 15 else f"not read, {ind['n_read']}")
        shipc = "-" if ship is None else f"{fmt(ship['p50_um'])} / {fmt(ship['p90_um'])}, {ship['n_read']}"
        dev = " (dev pair)" if s in DEV else ""
        out.append(f"| {s}{dev} | {st} | {t.group(1) if t else '-'} | {m.group(1) if m else 'not measured'} | {fmt(float(x['p90_um']))} | {indc} | {shipc} |")
out.append("")
open(dst, "w").write("\n".join(out))
print("\n".join(out))
