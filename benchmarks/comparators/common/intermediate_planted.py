import csv, glob, json, os, sys
R = "<work>/comparators/work/runs"
LABEL = "intermediate 3f91bec (wheel SHA-256 dcdf4f85886945362ff51187ada7c5298392876d9b5814235f04b55b343d5a56), not in RESULTS.md"
rows = []
for planted in ("flip", "rot90", "rot180", "rot5", "rot30", "scale1.1", "offset10pct", "crop70", "warp"):
    for sec in ("tonsil_flh", "tonsil_rfh", "heart"):
        d = f"{R}/xenint3P/tissuetie/c3f91bec/A/{planted}/{sec}"
        fc = None
        for rs in ("set3t", "set3x"):
            p = f"{R}/{rs}/tissuetie/c7f2df43/A/{planted}/{sec}/result.json"
            if os.path.exists(p):
                fc = json.load(open(p))
        r = json.load(open(d + "/result.json")) if os.path.exists(d + "/result.json") else {}
        m = glob.glob(d + "/project/sections/*/layer/measurement.json")
        me = json.load(open(m[0])) if m else {}
        s = me.get("search") or {}
        rows.append([LABEL, sec, planted, "A", r.get("status", "not run"), r.get("p90_um"), r.get("median_um"), r.get("start_p90_um"), me.get("tier"), (fc or {}).get("p90_um"), (fc or {}).get("status"), s.get("choice_rule"), r.get("wall_s"), r.get("peak_rss_mb"), r.get("error")])
w = csv.writer(open(sys.argv[1], "w", newline=""), delimiter="\t")
w.writerow(["label", "section", "planted", "start", "status", "p90_um_3f91bec", "median_um_3f91bec", "start_p90_um", "tier_3f91bec", "p90_um_first_contact_7f2df43", "status_first_contact", "choice_rule", "wall_s", "peak_rss_mb", "error"])
w.writerows(rows)
