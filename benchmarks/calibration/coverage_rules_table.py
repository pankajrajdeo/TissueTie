import argparse
import csv
import glob
import json
from pathlib import Path

import numpy as np
from scipy import ndimage

COLUMNS = ["section", "test", "n_measured", "n_inconclusive", "covered_share", "largest_unread_share_all_pools",
           "unread_share_all_pools", "share_on_tissue", "tier_without_unread_rule", "passed_nucleus", "passed_tissue"]
UNREAD_MAX = 0.15
COVERED_MIN = 0.75
PASSED_MIN = 0.9


def largest_group(scenario):
    grid = {}
    for part in ("fit", "select", "report"):
        for x, y, st, *_ in scenario["parts"][part]["windows"]:
            grid[(x, y)] = st
    read = sum(1 for st in grid.values() if st in ("measured", "inconclusive"))
    keys = [k for k, st in grid.items() if st == "inconclusive"]
    if not keys or not read:
        return 0.0, 0.0
    xs, ys = [k[0] for k in keys], [k[1] for k in keys]
    arr = np.zeros((max(ys) - min(ys) + 1, max(xs) - min(xs) + 1), int)
    for x, y in keys:
        arr[y - min(ys), x - min(xs)] = 1
    lab, n = ndimage.label(arr, structure=np.ones((3, 3)))
    return int(np.bincount(lab.ravel())[1:].max()) / read, len(keys) / read


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("out")
    a = ap.parse_args()
    rows = []
    for f in sorted(glob.glob(str(Path(a.folder) / "*.json"))):
        d = json.load(open(f))
        for sc in d["scenarios"]:
            rep = sc["parts"]["report"]["windows"]
            m = sum(1 for w in rep if w[2] == "measured")
            i = sum(1 for w in rep if w[2] == "inconclusive")
            big, allinc = largest_group(sc)
            tag = sc["tag"].split("_")[0] if sc["tag"].startswith("block") else sc["tag"]
            r = sc["report"]
            rows.append([d["section"].split("/")[1], tag, m, i, round(m / max(m + i, 1), 4), round(big, 4), round(allinc, 4),
                         sc["share_on_tissue"], r["tier"], r["passed_nucleus"], r["passed_tissue"]])
    with open(a.out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS)
        w.writerows(rows)
    keep = [r[5] for r in rows if r[1] == "base" and r[4] >= COVERED_MIN and r[5] <= UNREAD_MAX and (r[10] or 0) >= PASSED_MIN]
    blocks = [r[5] for r in rows if r[1] == "block100"]
    print("largest base value among sections that keep a tier", max(keep), "smallest planted 100 um block", min(blocks),
          "margin", round(min(blocks) - max(keep), 3), "c", UNREAD_MAX)


if __name__ == "__main__":
    main()
