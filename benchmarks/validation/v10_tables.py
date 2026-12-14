import csv
import glob
import gzip
import json
import os
import shutil
import sys

import numpy as np

CONDITIONS = ["vendor", "tt_A", "histoalign", "tt_A_shift2", "tt_A_shift5", "tt_A_shift10", "tt_A_shift30"]
SCALES = ["tile", "cell"]
SHIFT_OF = {"tt_A": 0, "tt_A_shift2": 2, "tt_A_shift5": 5, "tt_A_shift10": 10, "tt_A_shift30": 30}


def read_tsv(path):
    with open(path) as f:
        return list(csv.DictReader(f, delimiter="\t"))


def write_tsv(path, rows, header):
    with open(path, "w") as f:
        f.write("\t".join(header) + "\n")
        for r in rows:
            f.write("\t".join("" if r.get(h) is None else (f"{r[h]:.6g}" if isinstance(r[h], float) else str(r[h])) for h in header) + "\n")


def wilcoxon_exact(d):
    from scipy.stats import wilcoxon

    d = np.asarray(d, float)
    if len(d) == 0 or np.all(d == 0):
        return None
    return float(wilcoxon(d, method="exact" if len(d) <= 50 and not np.any(d == 0) else "auto").pvalue)


def main(pulled, dest, out_dir="out", prefix="V10_"):
    folders = sorted(glob.glob(f"{pulled}/{out_dir}/*/"))
    status, runs, genes = [], [], []
    for f in folders:
        sid = os.path.basename(f.rstrip("/"))
        st = json.load(open(f + "status.json"))
        row = {"section": sid, "status": st["status"], "reason": st.get("reason"), "cells_with_counts_pool": st.get("cells_with_counts_pool"), "cells_sampled": st.get("cells_sampled"),
               "conditions_run": ",".join(st.get("conditions", [])), "conditions_not_run": json.dumps(st.get("skipped_conditions", {})) if st.get("skipped_conditions") else None, "he_um_per_px": st.get("he_um_per_px"), "wall_s": st.get("wall_s"),
               "weights_sha256": st.get("weights_sha256")}
        status.append(row)
        if st["status"] == "ok":
            runs += read_tsv(f + "runs.tsv")
            genes += read_tsv(f + "per_gene.tsv")
    write_tsv(f"{dest}/{prefix}sections.tsv", status, ["section", "status", "reason", "cells_with_counts_pool", "cells_sampled", "conditions_run", "conditions_not_run", "he_um_per_px", "wall_s", "weights_sha256"])
    hdr = list(runs[0].keys())
    with open(f"{dest}/{prefix}runs.tsv", "w") as f:
        f.write("\t".join(hdr) + "\n")
        for r in runs:
            f.write("\t".join(r[h] for h in hdr) + "\n")
    with open(f"{dest}/{prefix}per_gene.tsv", "w") as f:
        f.write("\t".join(genes[0].keys()) + "\n")
        for r in genes:
            f.write("\t".join(r.values()) + "\n")
    with open(f"{dest}/{prefix}targets.tsv", "w") as o:
        first = True
        for f in folders:
            p = f + "targets.tsv"
            if os.path.exists(p):
                lines = open(p).read().splitlines()
                o.write(("\n".join(lines) if first else "\n".join(lines[1:])) + "\n")
                first = False
    for name, out in (("cells.tsv.gz", f"{prefix}cells.tsv.gz"), ("crop_flags.tsv.gz", f"{prefix}crop_flags.tsv.gz")):
        with gzip.open(f"{dest}/{out}", "wt") as o:
            first = True
            for f in folders:
                p = f + name
                if os.path.exists(p):
                    with gzip.open(p, "rt") as i:
                        lines = i.read().splitlines()
                    if first:
                        o.write(lines[0] + "\n")
                    else:
                        pass
                    first = False
                    o.write("\n".join(lines[1:]) + "\n")
    r_of = {(r["section"], r["condition"], r["scale"]): float(r["mean_r"]) for r in runs}
    pad_of = {(r["section"], r["condition"], r["scale"]): float(r["padded_share"]) for r in runs}
    secs = sorted({r["section"] for r in runs})
    out = []
    for sc in SCALES:
        for c in CONDITIONS:
            have = [s for s in secs if (s, c, sc) in r_of]
            row = {"scale": sc, "condition": c, "shift_um": SHIFT_OF.get(c), "n_sections": len(have),
                   "mean_r_over_sections": float(np.mean([r_of[(s, c, sc)] for s in have])) if have else None,
                   "median_padded_share": float(np.median([pad_of[(s, c, sc)] for s in have])) if have else None,
                   "max_padded_share": float(np.max([pad_of[(s, c, sc)] for s in have])) if have else None}
            both = [s for s in have if (s, "vendor", sc) in r_of]
            d = np.array([r_of[(s, c, sc)] - r_of[(s, "vendor", sc)] for s in both])
            if c != "vendor" and len(d):
                row.update(n_paired_with_vendor=len(d), diff_vs_vendor_median=float(np.median(d)), diff_vs_vendor_min=float(d.min()), diff_vs_vendor_max=float(d.max()),
                           sections_lower_than_vendor=int((d < 0).sum()), wilcoxon_exact_p=wilcoxon_exact(d))
            if c.startswith("tt_A"):
                both0 = [s for s in have if (s, "tt_A", sc) in r_of]
                d0 = np.array([r_of[(s, c, sc)] - r_of[(s, "tt_A", sc)] for s in both0])
                if c != "tt_A" and len(d0):
                    row.update(diff_vs_shift0_median=float(np.median(d0)), diff_vs_shift0_min=float(d0.min()), diff_vs_shift0_max=float(d0.max()), sections_lower_than_shift0=int((d0 < 0).sum()), wilcoxon_exact_p_vs_shift0=wilcoxon_exact(d0))
            out.append(row)
    hdr = ["scale", "condition", "shift_um", "n_sections", "mean_r_over_sections", "median_padded_share", "max_padded_share", "n_paired_with_vendor", "diff_vs_vendor_median", "diff_vs_vendor_min", "diff_vs_vendor_max",
           "sections_lower_than_vendor", "wilcoxon_exact_p", "diff_vs_shift0_median", "diff_vs_shift0_min", "diff_vs_shift0_max", "sections_lower_than_shift0", "wilcoxon_exact_p_vs_shift0"]
    write_tsv(f"{dest}/{prefix}summary.tsv", out, hdr)
    counts = {}
    for r in runs:
        for a in json.loads(r["alpha_per_fold"]):
            counts[(r["scale"], a)] = counts.get((r["scale"], a), 0) + 1
    arows = [{"scale": s, "alpha": a, "folds_chosen": n, "share_of_folds_at_scale": n / sum(v for (s2, _), v in counts.items() if s2 == s)} for (s, a), n in sorted(counts.items())]
    write_tsv(f"{dest}/{prefix}alpha.tsv", arows, ["scale", "alpha", "folds_chosen", "share_of_folds_at_scale"])
    print(f"{len(secs)} sections with results, {len(status)} sections listed")


if __name__ == "__main__":
    main(*sys.argv[1:5])
