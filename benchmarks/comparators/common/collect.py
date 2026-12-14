import csv, glob, json, os, sys
import numpy as np

root = sys.argv[1]
out = sys.argv[2]
os.makedirs(out, exist_ok=True)
rows = []
for p in sorted(glob.glob(root + "/*/*/*/*/*/*/result.json")):
    d = json.load(open(p))
    d["run_set"] = p[len(root):].strip("/").split("/")[0]
    if d["run_set"].startswith("xenint"):
        continue
    parts = p[len(root):].strip("/").split("/")
    d["tool"], d["setting"], d["start"], d["planted"] = parts[1], parts[2], parts[3], parts[4]
    if d.get("tool") == "pharaoh" and str(d.get("error") or "").startswith("[run_pharaoh] step failed (exit 2)") and "cli_stage2_orb" in str(d.get("error")):
        d["error"] = "PHARAOH's automatic registration found too few ORB and SIFT matches and asked for a manual initial alignment in its GUI, which a batch run cannot give; no transform"
    rows.append(d)
cols = ["run_set", "tool", "setting", "start", "planted", "set", "section", "status", "median_um", "p90_um", "max_um", "start_median_um", "start_p90_um", "aux_median_um", "aux_p90_um", "wall_s", "peak_rss_mb", "n_cpu", "manual_steps", "n_points", "w_um", "error", "notes", "prep_s", "wall_incl_prep_s"]
with open(out + "/sections.tsv", "w", newline="") as f:
    w = csv.writer(f, delimiter="\t")
    w.writerow(cols)
    for d in rows:
        w.writerow([("" if d.get(c) is None else (round(d[c], 3) if isinstance(d[c], float) else str(d[c]).replace("\t", " ").replace("\n", " "))) for c in cols])
print(len(rows), "rows")
