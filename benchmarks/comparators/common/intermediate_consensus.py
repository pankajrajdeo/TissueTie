import csv, glob, json, os, statistics, sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import eligibility as EL
import tier_floors as TF

first_dir, inter_dir, results_dir, dst_md, dst_tsv = sys.argv[1:6]
DEV = {"crc_P1"}
TIE = 0.5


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
rows2, wins2 = load(inter_dir)
rows = {**rows1, **rows2}
wins = {**wins1, **wins2}
secs = sorted({s for s, _ in rows if s not in DEV})
tiers = defaultdict(dict)
own = defaultdict(dict)
for wheel in ("3f91bec", "34e9d4b"):
    for r in csv.DictReader(open(f"{results_dir}/intermediate_{wheel}.tsv"), delimiter="\t"):
        tiers[f"tissuetie/c{wheel}/{r['start']}"][r["section"]] = r["tier"]
        own[f"tissuetie/c{wheel}/{r['start']}"][r["section"]] = r["own_reported_error_um"]
sec_rows = list(csv.DictReader(open(f"{results_dir}/sections.tsv"), delimiter="\t"))
import re
for x in sec_rows:
    if x["tool"] == "tissuetie" and x["setting"] == "c7f2df43" and x["planted"] == "none" and x["run_set"] in ("set1", "xen1"):
        m = re.search(r"tier (\w+)$", x.get("notes", "") or "")
        tiers[f"tissuetie/c7f2df43/{x['start']}"][x["section"]] = m.group(1) if m else "pending"
        mo = re.search(r"([\d.]+) um on tissue the fit did not see", x.get("notes", "") or "")
        own[f"tissuetie/c7f2df43/{x['start']}"][x["section"]] = mo.group(1) if mo else ""

LABELS = [("tissuetie/c7f2df43/A", "first contact 7f2df43 (reference)"), ("tissuetie/c7f2df43/B", "first contact 7f2df43 (reference)"),
          ("tissuetie/c3f91bec/A", "intermediate 3f91bec"), ("tissuetie/c3f91bec/B", "intermediate 3f91bec"),
          ("tissuetie/c34e9d4b/A", "intermediate 34e9d4b"), ("tissuetie/c34e9d4b/B", "intermediate 34e9d4b")]
REFS = [("histoalign/default/A", "histoalign"), ("10x shipped", "the shipped matrix")]


def fmt(v, sign=False):
    if v is None:
        return "-"
    return f"{v:+.2f}" if sign else f"{v:.2f}"


def paired(label, ref):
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


out, tsv = [], []
out.append("## Intermediate wheels 3f91bec and 34e9d4b under the nuclei-consensus scorer (intermediate; not part of the first-contact table)\n")
out.append("These are the stored placements of two wheels that came after the first-contact wheel 7f2df43, rescored under nuclei-consensus (thresholds frozen at 957b287) on the same frozen windows and the same segmentations as the first-contact table, so every window id is shared with histoalign and the shipped matrix. "
           "Both wheels were built after the first-contact outcomes had been seen and their design used them; the first-contact row is the reference for what the tool did before. Start A and start B are shown. "
           "TissueTie placements are the wheel's own stored transform record applied by that wheel's own transform function to every nucleus (placement 'exact'); histoalign and the shipped matrix come from the first-contact run. The 7f2df43 rows are also recomputed with the record (the first-contact table scored them from the 20,000-point sample before); both are listed in the first-contact section.\n")

out.append("### Paired per-section difference on shared windows: TissueTie minus the reference (um; negative means TissueTie's windows sit closer to the H&E nuclei)\n")
out.append("A section is included when both placements read at least 15 windows and share at least 15 read windows. The statistic per section is the median over the shared windows of the window vector length difference; sections, not windows, are the unit. 'lower' and 'higher' count sections whose median difference is negative and positive; 'differ by more than 0.5 um' counts sections whose median difference is beyond 0.5 um either way (0.5 um is the tie margin of this benchmark).\n")
out.append("| wheel | start | reference | sections | median of per-section median difference | sections lower | sections higher | sections differing by more than 0.5 um (lower / higher) |")
out.append("|---|---|---|---|---|---|---|---|")
per = {}
for label, tag in LABELS:
    for ref, rname in REFS:
        pr = paired(label, ref)
        per[(label, ref)] = pr
        if not pr:
            continue
        med = [v[0] for v in pr.values()]
        lo = sum(1 for m in med if m < 0)
        hi = sum(1 for m in med if m > 0)
        big_lo = sum(1 for m in med if m < -TIE)
        big_hi = sum(1 for m in med if m > TIE)
        out.append(f"| {tag} | {label[-1]} | {rname} | {len(med)} | {fmt(statistics.median(med), True)} | {lo} | {hi} | {big_lo + big_hi} ({big_lo} / {big_hi}) |")
        tsv.append({"wheel": tag, "start": label[-1], "reference": rname, "sections": len(med), "median_diff_um": statistics.median(med), "sections_lower": lo, "sections_higher": hi, "sections_beyond_0.5um": big_lo + big_hi})
out.append("")

out.append("### Per-section median difference, start A (um)\n")
heads = [(l, t) for l, t in LABELS if l.endswith("/A")]
out.append("| section | " + " | ".join(f"{t.split(' ')[-1] if 'reference' not in t else '7f2df43'} against {rn}" for l, t in heads for _, rn in REFS) + " |")
out.append("|---|" + "---|" * (len(heads) * len(REFS)))
for s in secs:
    cells = []
    for l, t in heads:
        for ref, rn in REFS:
            v = per.get((l, ref), {}).get(s)
            cells.append("-" if v is None else f"{v[0]:+.2f} ({v[1]})")
    out.append(f"| {s} | " + " | ".join(cells) + " |")
out.append("")
out.append("Cells give the section's median difference and, in brackets, the number of shared windows read.\n")

out.append("### Tier table with the prespecified floors\n")
out.append(TF.DEFINITION + "\n")
out.append(TF.HEADER)
out.append(TF.RULE)
for label, tag in LABELS:
    c = TF.evaluate(secs, {s: rows.get((s, label)) for s in secs}, {s: rows.get((s, "10x shipped")) for s in secs}, tiers[label])
    out.append(TF.row(f"{tag}, start {label[-1]}", c))
    if c["false_cert_sections"]:
        out.append(f"| {tag}, start {label[-1]}: false certifications | " + ", ".join(c["false_cert_sections"]) + " | | | | | | |")
    if c["false_refusal_sections"]:
        out.append(f"| {tag}, start {label[-1]}: false refusals | " + ", ".join(c["false_refusal_sections"]) + " | | | | | | |")
out.append("")
maps = defaultdict(set)
for (s, l), r in rows.items():
    if l.startswith("tissuetie/c3") and s not in DEV:
        maps[l].add(r.get("mapping"))
out.append("Placement kind per row: " + "; ".join(f"{l}: {'/'.join(sorted(str(m) for m in v))}" for l, v in sorted(maps.items())) + ".\n")
out.append("The tiers are the wheel's own, from the intermediate tables (intermediate_3f91bec.tsv, intermediate_34e9d4b.tsv); the independent p90 is the consensus scorer's.\n")
def pq(r, k):
    return "" if r is None or r.get(k) is None else round(r[k], 4)


sec_path = dst_tsv.replace(".tsv", "_sections.tsv")
with open(sec_path, "w", newline="") as f:
    w = csv.writer(f, delimiter="\t")
    w.writerow(["section", "wheel", "start", "tissuetie_windows_read", "tissuetie_p50_um", "tissuetie_p90_um", "histoalign_windows_read", "histoalign_p50_um", "histoalign_p90_um", "shipped_windows_read", "shipped_p50_um", "shipped_p90_um",
                "windows_shared_with_histoalign", "median_diff_vs_histoalign_um", "windows_shared_with_shipped", "median_diff_vs_shipped_um", "tier", "own_reported_error_um"])
    for label, tag in LABELS:
        for s in secs:
            a, h, sh = rows.get((s, label)), rows.get((s, "histoalign/default/A")), rows.get((s, "10x shipped"))
            if a is None:
                continue
            dh, ds = per.get((label, "histoalign/default/A"), {}).get(s), per.get((label, "10x shipped"), {}).get(s)
            w.writerow([s, tag.replace(" (reference)", ""), label[-1], a["n_read"], pq(a, "p50_um"), pq(a, "p90_um"), h["n_read"] if h else "", pq(h, "p50_um"), pq(h, "p90_um"), sh["n_read"] if sh else "", pq(sh, "p50_um"), pq(sh, "p90_um"),
                        dh[1] if dh else "", round(dh[0], 4) if dh else "", ds[1] if ds else "", round(ds[0], 4) if ds else "", tiers[label].get(s, ""), own[label].get(s, "")])
open(dst_md, "w").write("\n".join(out))
with open(dst_tsv, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(tsv[0].keys()), delimiter="\t")
    w.writeheader()
    w.writerows(tsv)
print("\n".join(out))
