import csv, glob, json, os, statistics, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eligibility as EL

indep_dir, pull_json, prev_json, out_tsv, out_md, wheel_label, NEW, PREV = sys.argv[1:9]
FIRST, HIST, SHIP = "tissuetie/c7f2df43", "histoalign/default/A", "10x shipped"
DEV = "crc_P1"
TIES = 0.5
rows_i = {}
for d_ in indep_dir.split(","):
    for f in glob.glob(d_ + "/*_indep.json"):
        for x in json.load(open(f)):
            rows_i[(x["section"], x["label"])] = x
pull = {(r["section"], r["start"]): r for r in json.load(open(pull_json))}
prev = {(r["section"], r["start"]): r for r in json.load(open(prev_json))}
sections = sorted({s for s, _ in pull}, key=lambda s: (s != DEV, not s.startswith("crc_P"), s))
scored = [s for s in sections if s != DEV]
native = [s for s in scored if not s.startswith("crc_P")]


def ind(sec, label):
    x = rows_i.get((sec, label))
    return x if x and x.get("p50_um") is not None else None


def f(v, n=2):
    return "-" if v is None else f"{v:.{n}f}"


def pair(x):
    return "not read" if x is None else f"{x['p50_um']:.2f} / {x['p90_um']:.2f}"


def pairn(x):
    return "not read" if x is None else f"{x['p50_um']:.2f} / {x['p90_um']:.2f} [{x['n_read']}]"


head = ["wheel", "section", "technology", "start", "status", "indep_p50_um", "indep_p90_um", "windows_read", "tier", "own_reported_error_um", "p90_vs_reference_um", "reference", "within_5um_of_shipped", "wall_s", "peak_rss_mb", "choice_rule", "supplied_frame_ground", "n_read_by_method",
        "previous_wheel_indep_p50_um", "previous_wheel_indep_p90_um", "previous_wheel_windows_read", "previous_wheel_tier", "first_contact_indep_p50_um", "first_contact_indep_p90_um", "histoalign_indep_p50_um", "histoalign_indep_p90_um", "shipped_indep_p50_um", "shipped_indep_p90_um"]
out = []
for sec in sections:
    for st in ("A", "B"):
        r = pull.get((sec, st), {"status": "not run"})
        pv = prev.get((sec, st), {})
        x, px = rows_i.get((sec, f"{NEW}/{st}")), rows_i.get((sec, f"{PREV}/{st}"))
        fc, h, sh = ind(sec, f"{FIRST}/{st}"), (ind(sec, HIST) if st == "A" else None), ind(sec, SHIP)
        matrix = not sec.startswith("crc_P")
        p90 = r.get("p90_um")
        ground = ""
        if st == "B":
            ground = ("set aside: " + r["set_aside_cause"]) if r.get("set_aside_cause") else ("kept" if r.get("status") == "ok" else "")
        out.append([wheel_label, sec, "10x Xenium" if matrix else "10x landmark pair (CRC)", st, r.get("status"),
                    f(x and x.get("p50_um")), f(x and x.get("p90_um")), (x or {}).get("n_read", "-"), r.get("tier"), f(r.get("own_error_um")), f(p90),
                    "10x shipped Explorer matrix" if matrix else "10x landmarks (8 keypoints)",
                    ("yes" if p90 is not None and p90 <= 5 else "no") if matrix and r.get("status") == "ok" else "-",
                    f(r.get("wall_s"), 0), f(r.get("peak_rss_mb"), 0), r.get("choice_rule") or "", ground, json.dumps(r.get("n_read_by_method")) if r.get("n_read_by_method") else "",
                    f(px and px.get("p50_um")), f(px and px.get("p90_um")), (px or {}).get("n_read", "-"), pv.get("tier"),
                    f(fc and fc["p50_um"]), f(fc and fc["p90_um"]), f(h and h["p50_um"]), f(h and h["p90_um"]), f(sh and sh["p50_um"]), f(sh and sh["p90_um"])])
with open(out_tsv, "w", newline="") as fh:
    w = csv.writer(fh, delimiter="\t")
    w.writerow(head)
    w.writerows(out)

lines = []


def med(v):
    v = [a for a in v if a is not None]
    return statistics.median(v) if v else None


for st in ("A", "B"):
    lines.append(f"\nSTART {st}: independent p50 / p90 (um) per section; windows read of 60 in brackets; {wheel_label}")
    lines.append("section | previous wheel | this wheel | histoalign | 10x shipped | tier previous -> this | own error | within 5 um of matrix | wall s | peak MB")
    for sec in [DEV] + scored:
        r = pull.get((sec, st), {})
        pv = prev.get((sec, st), {})
        w5 = "-"
        if not sec.startswith("crc_P") and r.get("status") == "ok":
            w5 = "yes" if (r.get("p90_um") or 1e9) <= 5 else f"no ({r.get('p90_um'):.0f} um)"
        tag = " (dev pair, not scored)" if sec == DEV else ""
        lines.append(" | ".join([sec + tag, pairn(rows_i.get((sec, f"{PREV}/{st}")) if ind(sec, f"{PREV}/{st}") else None), pairn(rows_i.get((sec, f"{NEW}/{st}")) if ind(sec, f"{NEW}/{st}") else None),
                                 pairn(ind(sec, HIST)) if st == "A" else "n/a", pairn(ind(sec, SHIP)), f"{pv.get('tier')} -> {r.get('tier')}", f(r.get("own_error_um")), w5, f(r.get("wall_s"), 0), f(r.get("peak_rss_mb"), 0)]))
    labs = [f"{PREV}/{st}", f"{NEW}/{st}"] + ([HIST] if st == "A" else []) + [SHIP]
    lines.append("")
    lines.append("medians p50 / p90 (columns: " + " | ".join(labs) + ") under the eligibility rule (every placement compared has at least N readable windows):")
    lines += EL.sensitivity_lines(rows_i, labs, scored)
    for t in EL.SENSITIVITY:
        keep = EL.common_sections(rows_i, labs, scored, t)
        for key, name in (("p50_um", "p50"), ("p90_um", "p90")):
            for ref, rn in ((SHIP, "shipped"), (HIST, "histoalign"), (PREV, "previous wheel")):
                if ref == HIST and st == "B":
                    continue
                refl = ref if ref in (SHIP, HIST) else f"{ref}/{st}"
                b = w_ = t_ = 0
                for s in keep:
                    d = rows_i[(s, f"{NEW}/{st}")][key] - rows_i[(s, refl)][key]
                    if d < -TIES: b += 1
                    elif d > TIES: w_ += 1
                    else: t_ += 1
                lines.append(f"N>={t}: {name}: this wheel better / worse / tie (0.5 um) vs {rn}: {b} / {w_} / {t_} (n={len(keep)})")
    tn, tp = {}, {}
    for s in scored:
        tn[pull.get((s, st), {}).get("tier") or "none"] = tn.get(pull.get((s, st), {}).get("tier") or "none", 0) + 1
        tp[prev.get((s, st), {}).get("tier") or "none"] = tp.get(prev.get((s, st), {}).get("tier") or "none", 0) + 1
    lines.append("tier counts, this wheel: " + ", ".join(f"{k} {v}" for k, v in sorted(tn.items())) + "; previous wheel: " + ", ".join(f"{k} {v}" for k, v in sorted(tp.items())))
    for s in scored:
        a, b = prev.get((s, st), {}).get("tier"), pull.get((s, st), {}).get("tier")
        if a != b:
            lines.append(f"  tier changed {s}: {a} -> {b}; reason now: {(pull.get((s, st), {}).get('reason') or '')[:300]}")
    lines.append("tier check, every nucleus_verified section: independent p90 (windows read), own error, difference")
    nv = [s for s in scored if pull.get((s, st), {}).get("tier") == "nucleus_verified"]
    for s in nv:
        x = ind(s, f"{NEW}/{st}")
        r = pull[(s, st)]
        o = r.get("own_error_um")
        lines.append(f"  {s}: indep p90 {f(x and x['p90_um'])} ({(rows_i.get((s, f'{NEW}/{st}')) or {}).get('n_read', 0)}), own {f(o)}, own minus indep {f(None if (x is None or o is None) else o - x['p90_um'])}" + ("  [indep p90 >= 2.5]" if x and x["p90_um"] >= 2.5 else ""))
    lines.append(f"  nucleus_verified n={len(nv)}; own error within 0.3 um of independent p90: {sum(1 for s in nv if ind(s, f'{NEW}/{st}') and pull[(s, st)].get('own_error_um') is not None and abs(pull[(s, st)]['own_error_um'] - ind(s, f'{NEW}/{st}')['p90_um']) <= 0.3)} of {len(nv)}")
    for name, group in (("all 16 scored", scored), ("14 native", native)):
        wm = med([pull.get((s, st), {}).get("wall_s") for s in group]); rm = med([pull.get((s, st), {}).get("peak_rss_mb") for s in group])
        lines.append(f"median wall / peak RSS, {name}: {f(wm, 0)} s / {f(rm, 0)} MB (previous wheel: {f(med([prev.get((s, st), {}).get('wall_s') for s in group]), 0)} s / {f(med([prev.get((s, st), {}).get('peak_rss_mb') for s in group]), 0)} MB)")
    lines.append("worse than previous wheel by more than 0.5 um (p50 or p90):")
    nworse = 0
    for s in scored:
        a, b = ind(s, f"{NEW}/{st}"), ind(s, f"{PREV}/{st}")
        r = pull.get((s, st), {})
        if a and b and (a["p50_um"] - b["p50_um"] > TIES or a["p90_um"] - b["p90_um"] > TIES):
            nworse += 1
            lines.append(f"  {s}: {pair(b)} -> {pair(a)}; tier {r.get('tier')}; reason: {r.get('reason')}")
        elif a is None and b is not None:
            nworse += 1
            lines.append(f"  {s}: previous {pair(b)} -> this wheel not read; status {r.get('status')}; tier {r.get('tier')}; reason: {r.get('reason')}")
    if not nworse:
        lines.append("  none")
    if st == "B":
        lines.append("start B supplied-frame grounds:")
        for s in [DEV] + scored:
            r = pull.get((s, "B"), {})
            g = ("set aside: " + str(r.get("set_aside_cause"))) if r.get("set_aside_cause") else ("kept" if r.get("status") == "ok" else str(r.get("status")))
            lines.append(f"  {s}: {g}; p90 vs reference {f(r.get('p90_um'))}")
open(out_md, "w").write("\n".join(lines) + "\n")
print("\n".join(lines))
