import csv, glob, json, os, re, statistics, sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import eligibility as EL
import tier_floors as TF

first_dir, final_dir, sections_tsv, hd_summary_dir, cost_tsv, sha8, out_dir = sys.argv[1:8]
WHEEL = f"tissuetie/c{sha8}"
FIRST_WHEEL = "tissuetie/c7f2df43"
DEV = ["crc_P1"]
BEFORE_FREEZE = ["kidney_ccrcc", "lymph_node_5k", "mouse_femur_formic", "pancreas_cancer"]
TIE = 0.5
os.makedirs(out_dir, exist_ok=True)


def load(d):
    rows, wins = {}, defaultdict(dict)
    for p in sorted(glob.glob(d + "/*_indep.json")):
        for r in json.load(open(p)):
            rows[(r["section"], r["label"])] = r
    for p in sorted(glob.glob(d + "/*_windows.tsv")):
        for r in csv.DictReader(open(p), delimiter="\t"):
            if r["read"] == "True":
                wins[(r["section"], r["label"])][r["window_id"]] = float(r["vector_um"])
    return rows, wins


rows1, wins1 = load(first_dir)
rows2, wins2 = load(final_dir)
rows = {**rows1, **rows2}
wins = {**wins1, **wins2}
all_secs = sorted({s for s, _ in rows})
SEEN = sorted(s for s in all_secs if s not in DEV and s not in BEFORE_FREEZE)
COHORTS = [
    ("first contact (wheel 7f2df43, frozen table)", [FIRST_WHEEL], SEEN),
    ("outcome-informed rerun (frozen wheel on the sections whose outcomes were seen)", [WHEEL], SEEN),
    ("seen before freeze (priority-2 Xenium sections first scored with wheel 7f2df43 before the cohort was named)", [WHEEL, FIRST_WHEEL], [s for s in BEFORE_FREEZE if s in all_secs]),
    ("development pair crc_P1 (reported apart: the first-contact wheel was tuned on it)", [WHEEL, FIRST_WHEEL], [s for s in DEV if s in all_secs]),
]

tiers, own = defaultdict(dict), defaultdict(dict)
for x in csv.DictReader(open(sections_tsv), delimiter="\t"):
    if x["tool"] == "tissuetie" and x["planted"] == "none" and x["run_set"] in ("set1", "xen1", "xen2"):
        label = f"tissuetie/{x['setting']}/{x['start']}"
        m = re.search(r"tier (\w+)$", x.get("notes", "") or "")
        tiers[label][x["section"]] = m.group(1) if m else "pending"
        mo = re.search(r"([\d.]+) um on tissue the fit did not see", x.get("notes", "") or "")
        own[label][x["section"]] = mo.group(1) if mo else ""

REFS = [("histoalign/default/A", "histoalign"), ("10x shipped", "the shipped matrix")]


def fmt(v, sign=False):
    if v is None:
        return "-"
    return f"{v:+.2f}" if sign else f"{v:.2f}"


def pq(r, k):
    return "" if r is None or r.get(k) is None else round(r[k], 4)


def paired(label, ref, secs):
    out = {}
    for s in secs:
        a, b = rows.get((s, label)), rows.get((s, ref))
        if not (EL.readable(a) and EL.readable(b)):
            continue
        wa, wb = wins.get((s, label), {}), wins.get((s, ref), {})
        common = [w for w in wa if w in wb]
        if len(common) < EL.MIN_WINDOWS:
            continue
        d = [wa[w] - wb[w] for w in common]
        out[s] = (statistics.median(d), len(common), sum(1 for x in d if x < 0), sum(1 for x in d if x > 0))
    return out


out, summary, per_section = [], [], []
out.append(f"## Final run: frozen wheel {sha8} under the nuclei-consensus scorer (thresholds frozen at 957b287)\n")
out.append(TF.DEFINITION + "\n")
pooled = defaultdict(lambda: {"sections": [], "ind": {}, "ship": {}, "tiers": {}})

for name, labels_w, secs in COHORTS:
    if not secs:
        continue
    out.append(f"### Cohort: {name}\n")
    out.append("Sections: " + ", ".join(secs) + ".\n")
    if name.startswith("seen before freeze"):
        out.append(f"These four sections were first scored with wheel {FIRST_WHEEL.split('/')[-1]} on 11 December 2026, before the cohort was named; the wheel changed afterwards, and the {FIRST_WHEEL.split('/')[-1]} rows below are that first scoring.\n")
    out.append("| wheel | start | reference | sections | median of per-section median difference (um) | sections lower | sections higher | sections differing by more than 0.5 um (lower / higher) |")
    out.append("|---|---|---|---|---|---|---|---|")
    per = {}
    for w in labels_w:
        for start in ("A", "B"):
            label = f"{w}/{start}"
            for ref, rname in REFS:
                pr = paired(label, ref, secs)
                per[(label, ref)] = pr
                if not pr:
                    continue
                med = [v[0] for v in pr.values()]
                lo, hi = sum(1 for m in med if m < 0), sum(1 for m in med if m > 0)
                bl, bh = sum(1 for m in med if m < -TIE), sum(1 for m in med if m > TIE)
                out.append(f"| {w.split('/')[-1]} | {start} | {rname} | {len(med)} | {fmt(statistics.median(med), True)} | {lo} | {hi} | {bl + bh} ({bl} / {bh}) |")
                summary.append({"cohort": name, "wheel": w.split("/")[-1], "start": start, "reference": rname, "sections": len(med),
                                "median_diff_um": statistics.median(med), "sections_lower": lo, "sections_higher": hi, "sections_beyond_0.5um": bl + bh})
    out.append("")
    out.append("Tier table with the prespecified floors (the tier is the wheel's own; the independent p90 is the consensus scorer's):\n")
    out.append(TF.HEADER)
    out.append(TF.RULE)
    for w in labels_w:
        for start in ("A", "B"):
            label = f"{w}/{start}"
            if label not in tiers:
                continue
            c = TF.evaluate(secs, {s: rows.get((s, label)) for s in secs}, {s: rows.get((s, "10x shipped")) for s in secs}, tiers[label])
            out.append(TF.row(f"{w.split('/')[-1]}, start {start}", c))
            for key, word in (("false_cert_sections", "false certifications"), ("false_refusal_sections", "false refusals")):
                if c[key]:
                    out.append(f"| {w.split('/')[-1]}, start {start}: {word} | " + ", ".join(c[key]) + " | | | | | | |")
            if w == WHEEL and name.startswith(("outcome", "seen before freeze")):
                p = pooled[start]
                for s in secs:
                    p["sections"].append(s)
                    p["ind"][s] = rows.get((s, label))
                    p["ship"][s] = rows.get((s, "10x shipped"))
                    if s in tiers[label]:
                        p["tiers"][s] = tiers[label][s]
    out.append("")
    for w in labels_w:
        for start in ("A", "B"):
            label = f"{w}/{start}"
            for s in secs:
                a, h, sh = rows.get((s, label)), rows.get((s, "histoalign/default/A")), rows.get((s, "10x shipped"))
                if a is None:
                    continue
                dh, ds = per.get((label, "histoalign/default/A"), {}).get(s), per.get((label, "10x shipped"), {}).get(s)
                per_section.append([name, s, w.split("/")[-1], start, a["n_read"], pq(a, "p50_um"), pq(a, "p90_um"), h["n_read"] if h else "", pq(h, "p50_um"), pq(h, "p90_um"),
                                    sh["n_read"] if sh else "", pq(sh, "p50_um"), pq(sh, "p90_um"), dh[1] if dh else "", round(dh[0], 4) if dh else "",
                                    ds[1] if ds else "", round(ds[0], 4) if ds else "", tiers[label].get(s, ""), own[label].get(s, ""), a.get("mapping", "")])

out.append(f"### Pooled over all technologies, frozen wheel {sha8}, outcome-informed rerun plus the seen-before-freeze sections\n")
out.append(TF.HEADER)
out.append(TF.RULE)
for start in ("A", "B"):
    p = pooled[start]
    if p["sections"]:
        c = TF.evaluate(p["sections"], p["ind"], p["ship"], p["tiers"])
        out.append(TF.row(f"{sha8}, start {start}, {len(p['sections'])} sections", c))
        for key, word in (("false_cert_sections", "false certifications"), ("false_refusal_sections", "false refusals")):
            if c[key]:
                out.append(f"| start {start}: {word} | " + ", ".join(c[key]) + " | | | | | | |")
out.append("")

hdr = ["cohort", "section", "wheel", "start", "tissuetie_windows_read", "tissuetie_p50_um", "tissuetie_p90_um", "histoalign_windows_read", "histoalign_p50_um", "histoalign_p90_um",
       "shipped_windows_read", "shipped_p50_um", "shipped_p90_um", "windows_shared_with_histoalign", "median_diff_vs_histoalign_um", "windows_shared_with_shipped",
       "median_diff_vs_shipped_um", "tier", "own_reported_error_um", "placement"]
with open(f"{out_dir}/final_{sha8}_sections.tsv", "w", newline="") as f:
    w = csv.writer(f, delimiter="\t")
    w.writerow(hdr)
    w.writerows(per_section)
if summary:
    with open(f"{out_dir}/final_{sha8}_summary.tsv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0]), delimiter="\t")
        w.writeheader()
        w.writerows(summary)

sec_all = list(csv.DictReader(open(sections_tsv), delimiter="\t"))
LAYER_CROP, HE_CROP = "crop70 (layer cropped)", "crop70 (H&E cropped)"
TRANSFORMS = ["flip", "rot180", "offset10pct", "rot5", "rot30", "rot90", "scale1.1", LAYER_CROP, HE_CROP, "warp"]
planted = [dict(x) for x in sec_all if x["run_set"] in ("set3t", "set3x", "set3h") and (x["setting"] == f"c{sha8}" or x["tool"] != "tissuetie")]
for x in planted:
    if x["planted"] == "crop70":
        x["planted"] = HE_CROP if x["run_set"] == "set3h" else LAYER_CROP
pp_file = f"{out_dir}/final_{sha8}_histoalign_per_piece.tsv"
pp = {}
if os.path.exists(pp_file):
    for r in csv.DictReader(open(pp_file), delimiter="\t"):
        pp[(r["section"], r["planted"])] = r
for x in planted:
    r = pp.get((x["section"], x["planted"])) if (x["tool"] == "histoalign" and x["planted"] == "warp") else None
    x["per_piece_median_um"] = r["per_piece_median_um"] if r else ""
    x["per_piece_p90_um"] = r["per_piece_p90_um"] if r else ""
    x["per_piece_within_3um"] = r["per_piece_within_3um"] if r else ""
    x["shown_um"] = x["per_piece_median_um"] or x["median_um"]
if planted:
    groups = [("eight Xenium sections (set3x; histoalign and the H&E-cropped TissueTie rows are the set3h runs on these eight sections)", {"set3x"}), ("both tonsil sections (set3t; histoalign and the H&E-cropped TissueTie rows are the set3h runs on these two sections)", {"set3t"})]
    out.append("### Planted transforms (per-section rows in final_%s_planted_sections.tsv)\n" % sha8)
    out.append("The cell is the median over sections of each run's median error in um, with the number of sections that returned a result over the number planted. 'not run' means no run was made for that cell; a run that failed counts as a section without a result and is not dropped from the denominator; a cell where every run failed reads failed k/N, and a cell where some failed carries the failed count. histoalign's runs and TissueTie's H&E-cropped runs are stored under run set set3h for all ten sections and are assigned here to the table that holds their section. TissueTie rows are the frozen wheel; the planted runs of histoalign and the H&E-cropped runs of TissueTie plant the transform on the H&E copy and the planting time is recorded apart (prep_s) and taken out of the wall time. 'crop70 (layer cropped)' crops the molecular layer to its top left 70 percent of each side and leaves the H&E whole; 'crop70 (H&E cropped)' crops the H&E the same way and leaves the Xenium files whole, and both tools were given that second form.\n")
    gl = {}
    FOOT = {
        ("histoalign", "default", "warp"): "per-block [a]",
        ("histoalign", "default", HE_CROP): "tool error [b]",
        ("tissuetie", f"c{sha8}", HE_CROP): "same input [c]",
    }
    for gname, rsets in groups:
        expect = sorted({x["section"] for x in planted if x["run_set"] in rsets and x["tool"] == "tissuetie"})
        if not expect:
            continue
        rows_g = [x for x in planted if x["run_set"] in rsets or (x["run_set"] == "set3h" and x["section"] in expect)]
        keys = sorted({(x["tool"], x["setting"]) for x in rows_g} | {("histoalign", "default")})
        out.append(f"#### {gname}, {len(expect)} sections\n")
        out.append("| tool | setting | " + " | ".join(TRANSFORMS) + " |")
        out.append("|---|---|" + "---|" * len(TRANSFORMS))
        for t, s in keys:
            cells = []
            for tr in TRANSFORMS:
                rr = {x["section"]: x for x in rows_g if x["tool"] == t and x["setting"] == s and x["planted"] == tr}
                if not rr:
                    cells.append("not run")
                    continue
                vals = [float(x["shown_um"]) for x in rr.values() if x["status"] == "ok" and x["shown_um"] not in ("", None)]
                nfail = sum(1 for x in rr.values() if x["status"] == "failed")
                if not vals and nfail:
                    cell = f"failed {nfail}/{len(expect)}"
                else:
                    cell = f"{fmt(statistics.median(vals)) if vals else '-'} ({len(vals)}/{len(expect)}" + (f"; {nfail} failed)" if nfail else ")")
                if (t, s, tr) in FOOT:
                    cell += " " + FOOT[(t, s, tr)]
                if t == "tissuetie" and tr == HE_CROP:
                    tiers_ = [re.search(r"tier (\w+)$", x.get("notes", "") or "") for x in rr.values()]
                    tc = defaultdict(int)
                    for m_ in tiers_:
                        tc[m_.group(1) if m_ else "none"] += 1
                    cell += " tiers " + ", ".join(f"{k} {v}" for k, v in sorted(tc.items()))
                cells.append(cell)
                if t == "histoalign" and tr == "warp":
                    ha = [x for x in rr.values() if x["status"] == "ok" and x["per_piece_median_um"]]
                    gl[gname.split(" (")[0]] = (statistics.median(float(x["median_um"]) for x in ha), sum(1 for x in ha if float(x["per_piece_median_um"]) <= 3.0), sum(1 for x in ha if float(x["per_piece_p90_um"]) <= 3.0), len(ha))
            out.append(f"| {t} | {s} | " + " | ".join(cells) + " |")
        out.append("")
    out.append("Footnotes to the planted tables:\n")
    g8, g2 = gl.get("eight Xenium sections"), gl.get("both tonsil sections")
    if g8 and g2:
        out.append(f"[a] per-block: the cell scores the transform histoalign records for each 2 mm block in per_piece_transforms.json, applied to each evaluation point through the block that holds it (benchmarks/comparators/tools/histoalign/per_piece.py; block membership is rebuilt from the block core rectangles in cache/global.json because the label image is deleted after the run, points farther than 100 um from every core take the global affine). The single global affine the tool exports, which is what the earlier tables scored, gives a median of section medians of {g8[0]:.2f} um on the eight sections and {g2[0]:.2f} um on the tonsils. Sections whose per-block median is within 3 um: {g8[1]} of {g8[3]} (p90 within 3 um: {g8[2]}) and {g2[1]} of {g2[3]} (p90 within 3 um: {g2[2]}). For a single section the tool's own cell export uses the global affine and records the per-block transform as an additional output. The reader reproduces the stored global-matrix error to 1e-9 um on all ten warp runs and, on the ten flip runs, differs from the global-matrix score by at most 0.12 um (final_{sha8}_histoalign_per_piece.tsv).\n")
    out.append("[b] tool error: in 9 of 10 sections histoalign's global stage found an orientation and affine on the H&E-cropped copy and its refinement stage then crashed in SimpleITK with 'Refusing to change spacing from [1, 1] to [0.0357143, 0]' (zero-valued ITK spacing, refine.py mi_affine); the heart section stopped earlier with 'No orientation produced a reliable match'. The failed runs are listed as failed, not scored at the starting error.\n")
    out.append("[c] same input: the frozen wheel was run on the same H&E-cropped input as histoalign (top left 70 percent of each side of the native H&E, origin unchanged, full Xenium bundle and morphology image). The planted copies are deleted after each run, so each run regenerated its copy with common/plant_he.py and seed 0, the code histoalign's runs used.\n")
    with open(f"{out_dir}/final_{sha8}_planted_sections.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["run_set", "section", "planted", "tool", "setting", "start", "status", "start_median_um", "median_um", "p90_um", "tier", "prep_s", "wall_s", "wall_incl_prep_s", "per_piece_median_um", "per_piece_p90_um", "per_piece_within_3um"])
        for x in planted:
            m = re.search(r"tier (\w+)$", x.get("notes", "") or "")
            w.writerow([x["run_set"], x["section"], x["planted"], x["tool"], x["setting"], x["start"], x["status"], x["start_median_um"], x["median_um"], x["p90_um"], m.group(1) if m else "",
                        x.get("prep_s", ""), x.get("wall_s", ""), x.get("wall_incl_prep_s", ""), x["per_piece_median_um"], x["per_piece_p90_um"], x["per_piece_within_3um"]])

hd_rows = []
for x in sec_all:
    if x["run_set"] in ("hdb_dev", "hdb_lockbox") and (x["tool"] != "tissuetie" or x["setting"] == f"c{sha8}"):
        m = re.search(r"tier (\w+)$", x.get("notes", "") or "")
        hd_rows.append([("development pair" if x["run_set"] == "hdb_dev" else "held-back (Visium HD)"), x["section"], x["tool"], x["setting"], x["start"], x["status"],
                        x["start_median_um"], x["median_um"], x["p90_um"], m.group(1) if m else "", "array-grid frame; reference is the vendor registration (not an independent truth)"])
for p in sorted(glob.glob(f"{hd_summary_dir}/*/tissuetie_shipped_frame_reference/c{sha8}/*/bin_8/summary.tsv")):
    cell = p.split("/")[-6]
    r = next(csv.DictReader(open(p), delimiter="\t"))
    hd_rows.append([("development pair" if cell == "hdb_dev" else "held-back (Visium HD)"), r["section"], "tissuetie shipped frame, hires reference", f"c{sha8}", "vendor", r["status"],
                    "", "", r["residual_um"], r["tier"] or "pending", "vendor frame: the start is the reference, so this measures agreement with the registration, not recovery; wall %s s, peak %s MB" % (r["wall_s"], r["peak_rss_mb"])])
if hd_rows:
    out.append("### Visium HD (reference is the vendor's fiducial registration, not an independent truth; per-section rows in final_%s_hd_sections.tsv)\n" % sha8)
    out.append("| cohort | section | tool | setting | start | status | median error (um) | p90 (um) | tier |")
    out.append("|---|---|---|---|---|---|---|---|---|")
    for r in hd_rows:
        out.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]} | {r[7]} | {r[8]} | {r[9]} |")
    out.append("")
    with open(f"{out_dir}/final_{sha8}_hd_sections.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["cohort", "section", "tool", "setting", "start", "status", "start_median_um", "median_um", "p90_um", "tier", "note"])
        w.writerows(hd_rows)

if os.path.exists(cost_tsv):
    cost = list(csv.DictReader(open(cost_tsv), delimiter="\t"))
    by = defaultdict(list)
    for r in cost:
        by[(r["section"], r["tool"])].append((float(r["wall_s"]), float(r["tree_peak_mb"]), r["exit"]))
    out.append("### Same-node cost cohort (TissueTie and histoalign back to back on one node; wall and process-group peak memory per run, order alternated; per-section file final_%s_cost_sections.tsv)\n" % sha8)
    out.append("| section | tool | passes | exit codes | wall median (s) | peak memory median (MB) |")
    out.append("|---|---|---|---|---|---|")
    with open(f"{out_dir}/final_{sha8}_cost_sections.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["section", "tool", "passes", "exit_codes", "wall_median_s", "peak_mb_median"])
        for (s, t), v in sorted(by.items()):
            row = [s, t, len(v), "/".join(x[2] for x in v), round(statistics.median(x[0] for x in v), 1), round(statistics.median(x[1] for x in v))]
            w.writerow(row)
            out.append("| " + " | ".join(str(c) for c in row) + " |")
    out.append("")

open(f"{out_dir}/final_{sha8}.md", "w").write("\n".join(out))
print("\n".join(out))
