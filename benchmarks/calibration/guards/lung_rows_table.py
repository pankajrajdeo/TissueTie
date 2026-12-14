import json, glob, sys, collections
root = sys.argv[1]
rows = []
for f in sorted(glob.glob(root + "/*/*/*/result.json")):
    d = json.load(open(f))
    c = d.get("comparison") or {}
    rec = d.get("record") or {}
    rows.append((d["row"], d.get("case", "")[:40], d.get("expected"), d.get("handmade_tier"), rec.get("tier"), c.get("distance_median_um"), c.get("distance_p90_um"), c.get("same_placement"), d["align"].get("wall_s"), d["align"].get("peak_rss_mb"), d["align"].get("exit_status")))
print(len(rows))
for r in rows: print("|".join(str(x) for x in r))
