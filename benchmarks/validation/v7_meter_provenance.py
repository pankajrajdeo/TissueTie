import glob
import json
import os
import sys

R = "<work>/comparators/work/runs/v6x/histoalign/default/A/none"
B2 = "<work>/validation/V7/out_b2"
cols = ["section", "layout", "regions", "own_transforms", "own_alignment", "own_method", "own_matrix_max_abs_difference_from_exported_csv", "own_squares", "own_median_um",
        "tissuetie_squares", "tissuetie_median_um", "vendor_squares", "vendor_median_um"]
sys.stdout.write("\t".join(cols) + "\n")
for d in sorted(glob.glob(R + "/*")):
    sid, h = os.path.basename(d), d + "/ha_out"
    g = json.load(open(h + "/cache/global.json"))
    q = json.load(open(h + "/qc_final.json"))
    G = [[float(v) for v in ln.split(",")] for ln in open(h + "/he_to_xenium_global_alignment.csv").read().split() if ln.strip()]
    dev = max(abs(a - b) for ra, rb in zip(q["G"][:2], G[:2]) for a, b in zip(ra, rb))
    ext = {r["placement"]: r for r in map(json.loads, open(f"{B2}/{sid}.jsonl"))} if os.path.exists(f"{B2}/{sid}.jsonl") else {}
    t, v = ext.get("tissuetie_A_shift0", {}), ext.get("vendor", {})
    row = [sid, g.get("layout"), len(g.get("pieces", [])), q.get("transforms"), q.get("alignment"), q["summary"].get("method"), f"{dev:.3g}", q["summary"]["n_tiles"], round(q["summary"]["median_um"], 4),
           t.get("n_tiles"), None if t.get("median_um") is None else round(t["median_um"], 4), v.get("n_tiles"), None if v.get("median_um") is None else round(v["median_um"], 4)]
    sys.stdout.write("\t".join("" if x is None else str(x) for x in row) + "\n")
