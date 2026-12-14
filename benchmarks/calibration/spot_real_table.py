import argparse
import csv
import glob
import json
from pathlib import Path

import numpy as np

CALIBRATION = ("S-BSST1410", "E-MTAB-11640")
GOOD = ("correct",)
BAD_LAYER = ("layershift30", "layershift60", "layershift100", "layershift150")
BAD_FRAME = ("shift30", "shift45", "shift60", "shift100", "shift150", "mirror")
COLUMNS = ["dataset", "section", "role", "scenario", "shift_um", "pitch_um", "tier", "residual_p90_um", "covered_share",
           "passed_share", "footprint_p90_um", "footprint_limit_um", "share_on_tissue", "outline_p90_um", "outline_limit_um"]


def load(folder):
    rows = []
    for f in sorted(glob.glob(str(Path(folder) / "*.jsonl"))):
        for line in open(f):
            r = json.loads(line)
            r["dataset"], r["section"] = r["row"].split("/", 1)
            r["role"] = "calibration" if r["dataset"] in CALIBRATION else "reporting"
            rows.append(r)
    return rows


def _flat(r):
    fp, t = r.get("footprint") or {}, r.get("tissue") or {}
    return [r["dataset"], r["section"], r["role"], r["scenario"], r["shift_um"], r["pitch_um"], r["tier"], r["residual_p90_um"],
            r["covered_share"], r["passed_share"], fp.get("p90_um"), fp.get("limit_um"), t.get("share_on_tissue"),
            t.get("outline_p90_um"), t.get("outline_limit_um")]


def _rate(values):
    return round(float(np.mean(values)), 3) if len(values) else ""


def summary(rows):
    out = [["role", "scenario", "n_with_evidence", "refused_by_frame_residual", "footprint_over_0.35_pitch",
            "footprint_over_0.5_pitch", "covered_below_0.5", "covered_below_0.86", "outline_over_limit",
            "on_tissue_below_0.8", "covered_median"]]
    for role in ("calibration", "reporting"):
        for sc in GOOD + BAD_FRAME + BAD_LAYER + ("block100",):
            ev = [r for r in rows if r["role"] == role and r["scenario"] == sc and r.get("covered_share") is not None]
            if not ev:
                continue
            fp = [(r["footprint"] or {}).get("p90_um") or 0.0 for r in ev]
            pitch = [r["pitch_um"] for r in ev]
            out.append([role, sc, len(ev), _rate([(r["passed_share"] or 0) < 0.9 for r in ev]),
                        _rate([f > 0.35 * p for f, p in zip(fp, pitch)]), _rate([f > 0.5 * p for f, p in zip(fp, pitch)]),
                        _rate([r["covered_share"] < 0.5 for r in ev]), _rate([r["covered_share"] < 0.86 for r in ev]),
                        _rate([((r["tissue"] or {}).get("outline_p90_um") or 0) > ((r["tissue"] or {}).get("outline_limit_um") or 1e9) for r in ev]),
                        _rate([((r["tissue"] or {}).get("share_on_tissue") or 1) < 0.8 for r in ev]),
                        round(float(np.median([r["covered_share"] for r in ev])), 3)])
    return out


def thresholds(rows):
    out = [["check", "value_chosen_on_calibration", "bad_refused_calibration", "good_refused_calibration",
            "bad_refused_reporting", "good_refused_reporting", "separates"]]
    live = lambda r: r.get("covered_share") is not None
    pick = lambda scs, role: [r for r in rows if live(r) and r["scenario"] in scs and r["role"] == role]
    fpr = lambda r: ((r["footprint"] or {}).get("p90_um") or 0.0) / r["pitch_um"]
    on = lambda r: (r["tissue"] or {}).get("share_on_tissue") or 1.0
    bad_layer = BAD_LAYER[1:]
    checks = (("footprint_p90_over_pitch_above", fpr, lambda v, c: v > c, np.percentile, 5, bad_layer),
              ("covered_share_below", lambda r: r["covered_share"], lambda v, c: v < c, np.percentile, 95, bad_layer),
              ("share_on_tissue_below", on, lambda v, c: v < c, np.percentile, 95, bad_layer),
              ("frame_residual_passed_share_below", lambda r: r["passed_share"] or 0.0, lambda v, c: v < c, None, 0.9, BAD_FRAME))
    for name, f, refuses, q, level, bad_set in checks:
        cal_bad = np.array([f(r) for r in pick(bad_set, "calibration")])
        cut = float(q(cal_bad, level)) if q else level
        cells = []
        for role in ("calibration", "reporting"):
            bad = np.array([f(r) for r in pick(bad_set, role)])
            good = np.array([f(r) for r in pick(GOOD, role)])
            cells += [_rate(refuses(bad, cut)), _rate(refuses(good, cut))]
        usable = cells[0] != "" and cells[0] >= 0.95 and cells[1] != "" and cells[1] <= 0.05
        out.append([name, round(cut, 3)] + cells + ["yes" if usable else "no"])
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("out")
    a = ap.parse_args()
    rows = load(a.folder)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, table in (("spot_real.csv", [COLUMNS] + [_flat(r) for r in rows]), ("spot_real_summary.csv", summary(rows)),
                        ("spot_real_thresholds.csv", thresholds(rows))):
        with open(out / name, "w", newline="") as fh:
            csv.writer(fh).writerows(table)


if __name__ == "__main__":
    main()
