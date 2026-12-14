import json, os, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import sections as S
import nucstats as N
import refine as R

COLS = ["dataset", "section", "detector", "start_shift_um", "step", "n_windows", "n_points", "median_nn_um", "matched_share_8um", "null_matched_share_8um", "excess_8um", "p90_matched_8um", "mutual_p50_um", "mutual_p90_um",
        "mutual_p90_after_square_offset_um", "ha_median_offset_um", "ha_n_squares", "excess_28um", "tier_from_unseen"]


def fmt(v):
    return "" if v is None else ("%.4g" % v if isinstance(v, float) else str(v))


def main(ds, s, dets, shifts, out):
    smp = R.Sample(ds, s)
    rows = []
    for d in dets:
        for sh in shifts:
            vec = (sh * 0.70710678, sh * 0.70710678)
            res = R.ladder(smp, d, vec, do_profile=True)
            for step, stats in res.items():
                agg = N.aggregate(stats)
                if agg is None:
                    continue
                agg.update({"dataset": ds, "section": s, "detector": d, "start_shift_um": sh, "step": step, "tier_from_unseen": C.tier_from(agg)})
                rows.append(agg)
    new = not os.path.exists(out)
    with open(out, "a") as f:
        if new:
            f.write("\t".join(COLS) + "\n")
        for r in rows:
            f.write("\t".join(fmt(r.get(c)) for c in COLS) + "\n")
    print(ds, s, "rows", len(rows), flush=True)


if __name__ == "__main__":
    ds, s = sys.argv[1], sys.argv[2]
    dets = sys.argv[3].split(",")
    shifts = [float(x) for x in sys.argv[4].split(",")]
    d = S.WORK + "/ladder"
    os.makedirs(d, exist_ok=True)
    main(ds, s, dets, shifts, "%s/%s.tsv" % (d, s))
