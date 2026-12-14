import csv
import json
import sys

result, section, out = sys.argv[1:4]
d = json.load(open(result))
wall = float(d["wall_s"])
with open(out, "w", newline="") as fh:
    w = csv.writer(fh, delimiter="\t")
    w.writerow(["section", "stage", "seconds", "share", "calls", "peak_rss_mb_at_end"])
    for s in d["stages"]:
        w.writerow([section, s["stage"], round(s["wall_s"], 2), round(s["wall_s"] / wall, 4), s["calls"], s["rss_mb_at_end"]])
    w.writerow([section, "wall", wall, 1.0, 1, d["peak_rss_mb"]])
