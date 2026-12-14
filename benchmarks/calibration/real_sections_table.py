import argparse
import csv
import glob
import json
import math
from pathlib import Path

COLUMNS = ["section", "test", "planted_um", "trial", "tier", "covered", "passed_nucleus", "passed_tissue", "p90",
           "offset_change_um", "n_measured", "n_inconclusive", "n_resolved", "reason"]


def _row(section, test, planted, trial, r, change):
    return [section, test, planted, trial, r["tier"], r["covered_share"], r["passed_nucleus"], r["passed_tissue"],
            r["p90"], change, r["n_measured"], r["n_inconclusive"], r["n_resolved"], r["reason"] or ""]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("out")
    a = ap.parse_args()
    rows = []
    for f in sorted(glob.glob(str(Path(a.folder) / "*.json"))):
        d = json.load(open(f))
        base = d["shifts"]["0.0"]["median_offset_um"]
        for k, r in d["shifts"].items():
            change = ""
            if base and r["median_offset_um"]:
                change = round(math.hypot(r["median_offset_um"][0] - base[0], r["median_offset_um"][1] - base[1]), 2)
            rows.append(_row(d["section"], "shift", float(k), 0, r, change))
        for b in d["blocks"]:
            rows.append(_row(d["section"], "block", b["shift_um"], b["trial"], b, ""))
        for k, r in d["null"].items():
            rows.append(_row(d["section"], "null_" + k, "", 0, r, ""))
    with open(a.out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS)
        w.writerows(rows)


if __name__ == "__main__":
    main()
