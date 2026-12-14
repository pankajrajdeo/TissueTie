import csv, sys
from collections import defaultdict
import numpy as np

src, dst = sys.argv[1], sys.argv[2]
rows = list(csv.DictReader(open(src), delimiter="\t"))
INPUT_CLASS = {"cv_sift": "generic, common 2 um", "palom": "generic, common 2 um", "elastix": "generic, common 2 um", "wsireg": "generic, common 2 um", "valis": "generic, common 2 um",
               "pharaoh": "generic, common 2 um", "accredit": "generic, common 2 um", "histoalign": "native bundle", "histology_align": "native bundle", "tissuetie": "native bundle", "vendor": "vendor file"}
groups = defaultdict(list)
for r in rows:
    groups[(r["run_set"], r["tool"], r["setting"], r["start"], r["planted"])].append(r)
f = lambda v: float(v) if v not in ("", None) else np.nan
out = []
for k, g in sorted(groups.items()):
    run_set, tool, setting, start, planted = k
    ok = [r for r in g if r["status"] == "ok"]
    fl = [r for r in g if r["status"] == "failed"]
    na = [r for r in g if r["status"] == "not_applicable"]
    scored = ok + fl
    med_all = np.median([f(r["median_um"]) for r in scored]) if scored else np.nan
    p90_all = np.median([f(r["p90_um"]) for r in scored]) if scored else np.nan
    med_ok = np.median([f(r["median_um"]) for r in ok]) if ok else np.nan
    p90_ok = np.median([f(r["p90_um"]) for r in ok]) if ok else np.nan
    within = sum(1 for r in scored if r["status"] == "ok" and f(r["p90_um"]) <= 5.0)
    res = {"run_set": run_set, "tool": tool, "setting": setting, "start": start, "planted": planted, "input_class": INPUT_CLASS.get(tool, ""), "n_sections": len(g), "n_ran": len(ok), "n_failed": len(fl), "n_not_applicable": len(na),
           "n_p90_within_5um": within, "median_of_median_um_all": med_all, "median_of_p90_um_all": p90_all, "median_of_median_um_finished": med_ok, "median_of_p90_um_finished": p90_ok,
           "median_wall_s": np.median([f(r["wall_s"]) for r in scored]) if scored else np.nan, "max_peak_gb": max([f(r["peak_rss_mb"]) for r in scored] + [0]) / 1000,
           "first_error": next((r["error"] for r in fl if r["error"]), "") or next((r["error"] for r in na if r["error"]), "")}
    out.append(res)
cols = list(out[0].keys())
with open(dst, "w", newline="") as fh:
    w = csv.writer(fh, delimiter="\t")
    w.writerow(cols)
    for r in out:
        w.writerow([("%.3g" % v if isinstance(v, float) and not np.isnan(v) else ("" if isinstance(v, float) else v)) for v in r.values()])
print(len(out), "groups")
