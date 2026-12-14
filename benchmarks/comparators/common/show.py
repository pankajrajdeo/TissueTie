import glob, json, sys
for pat in ("/*/*/*/*/result.json", "/*/*/*/*/*/result.json"):
    for p in sorted(glob.glob(sys.argv[1] + pat)):
        try:
            d = json.load(open(p))
        except ValueError:
            continue
        if "tool" not in d or "section" not in d:
            continue
        r = lambda k: d.get(k) is not None and round(d[k], 2)
        print(d["tool"], d["setting"], d.get("start", "A"), d["planted"], d["section"], d["status"], r("median_um"), r("p90_um"), r("aux_median_um"), d["wall_s"], d["peak_rss_mb"], (d.get("error") or "")[:110])
