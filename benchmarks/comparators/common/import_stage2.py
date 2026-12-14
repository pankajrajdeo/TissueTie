import csv, sys

rows_path, ids_path, dst = sys.argv[1], sys.argv[2], sys.argv[3]
rows = list(csv.DictReader(open(rows_path), delimiter="\t"))
ids = [line.strip() for line in open(ids_path) if line.strip()]
cols = ["run_set", "tool", "setting", "start", "planted", "set", "section", "status", "median_um", "p90_um", "max_um", "start_median_um", "start_p90_um", "aux_median_um", "aux_p90_um", "wall_s", "peak_rss_mb", "n_cpu", "manual_steps", "n_points", "w_um", "error", "notes"]
out = []
for i in ids:
    ds, sec = i.split("/", 1)
    cand = [r for r in rows if r["set"] == ds and r["section"] == sec]
    withp90 = [r for r in cand if r["p90_um"] not in ("", None)]
    r = (withp90 or cand or [None])[0]
    if r is None:
        continue
    ok = bool(withp90)
    out.append({"run_set": "set2", "tool": "tissuetie", "setting": "stage2_30185ac", "start": "A", "planted": "none", "set": ds, "section": sec,
                "status": "ok" if ok else "failed", "median_um": r["median_um"], "p90_um": r["p90_um"], "max_um": r["max_um"],
                "wall_s": r["align_wall_s"], "peak_rss_mb": r["align_rss_mb"], "n_cpu": 8, "manual_steps": 0, "n_points": "",
                "error": "" if ok else (r["stderr_tail"] or "exit " + r["exit"])[-200:],
                "notes": f"stage 2 pilot on wheel 30185ac, variant {r['variant']}, tool tier {r['tool_tier']}, provisional"})
with open(dst, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=cols, delimiter="\t")
    w.writeheader()
    for o in out:
        w.writerow({c: o.get(c, "") for c in cols})
print(len(out), "rows")
