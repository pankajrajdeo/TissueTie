import csv, glob, json, os, sys

src_dir, out_file = sys.argv[1:3]
rows = []
for p in sorted(glob.glob(f"{src_dir}/perpiece_*.json")):
    rows += json.load(open(p))
cols = ["section", "planted", "n_points", "global_median_um", "global_p90_um", "per_piece_median_um", "per_piece_p90_um", "global_within_3um", "per_piece_within_3um", "points_with_a_piece", "pieces", "stored_global_median_um"]
with open(out_file, "w", newline="") as f:
    w = csv.writer(f, delimiter="\t")
    w.writerow(cols)
    for r in sorted(rows, key=lambda r: (r["planted"], r["section"])):
        w.writerow([round(r[c], 4) if isinstance(r[c], float) else r[c] for c in cols])
