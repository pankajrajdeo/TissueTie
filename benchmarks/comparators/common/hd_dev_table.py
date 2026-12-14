import csv, glob, json, os, sys

runs, shipped, out = sys.argv[1], sys.argv[2:-1], sys.argv[-1]
rows = []
for f in sorted(glob.glob(f"{runs}/*/*/*/*/hd_Human_Colon_Cancer_P1/result.json")):
    r = json.load(open(f))
    rows.append([r["tool"], r["setting"], r["start"], r["status"], "" if r.get("start_median_um") is None else round(r["start_median_um"], 1),
                 "" if r.get("median_um") is None else round(r["median_um"], 1), "" if r.get("p90_um") is None else round(r["p90_um"], 1),
                 r.get("wall_s", ""), r.get("peak_rss_mb", ""), (r.get("error") or "")[:160]])
with open(out, "w", newline="") as fh:
    w = csv.writer(fh, delimiter="\t")
    w.writerow(["tool", "setting", "start", "status", "start_median_um", "median_um", "p90_um", "wall_s", "peak_rss_mb", "error"])
    w.writerows(rows)
    for name, path in zip(("TissueTie, vendor frame, 8 um bins, no reference", "TissueTie, vendor frame, 2 um bins, hires image in folder",
                           "TissueTie, vendor frame, 8 um bins, hires image as --reference"), shipped):
        r = next(csv.DictReader(open(path), delimiter="\t"))
        w.writerow([name, "cec8efb8", "vendor", r["tier"] or "pending", "", "", r["residual_um"], r["wall_s"], r["peak_rss_mb"], r["next_steps"][:160]])
