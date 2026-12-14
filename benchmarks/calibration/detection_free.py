"""Evaluation of a detection-free retest for the inconclusive report windows: the layer's centroid raster correlated with the
haematoxylin optical density of one window (`align.cross_check` on that window, reach SEARCH_UM), the peak tested by its
sharpness against the sharpness of the same statistic on null layers, accepted only when it agrees with the median offset of
the measured neighbours within TOLERANCE_UM. Nothing here is adopted by the package. Run from LungChat's root like
coverage_rules.py: --out DIR --frames DIR."""
import argparse
import csv
import glob
import json
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from real_sections import BLOCK_SHARE, BLOCK_TRIALS, SECTIONS, SEED, _block_box, _context, _in_box  # noqa: E402

from tissuetie import align  # noqa: E402
from tissuetie.offsets import INCONCLUSIVE, MEASURED, NEIGHBOUR_RADIUS_UM, SEARCH_UM, neighbour_reference  # noqa: E402
from tissuetie.propose.nucleus_density import REPORT, WINDOW_UM  # noqa: E402
from tissuetie.pyramid import open_pyramid  # noqa: E402
from tissuetie.tissue import TissueMask  # noqa: E402

TOLERANCE_UM = 2.0


def _retest(pyr, points, mask):
    recs = align.window_records(pyr, points, align.tissue_windows(mask, REPORT), neighbours=True)
    state = np.asarray(recs["state"])
    centres = np.c_[recs["x"], recs["y"]] + WINDOW_UM / 2
    offsets = np.asarray(recs["offset"], float)
    usable = state == MEASURED
    ref = neighbour_reference(centres, offsets, usable, NEIGHBOUR_RADIUS_UM)
    rows = []
    for i in np.flatnonzero(state == INCONCLUSIVE):
        cc = align.cross_check(pyr, points, [(float(recs["x"][i]), float(recs["y"][i]))], 0, reach_um=SEARCH_UM)
        if not cc.get("measured"):
            continue
        peak = np.array(cc["peak_offset_um"], float)
        m = ref["median"][i]
        gap = float(np.hypot(*(peak - m))) if not np.isnan(m).any() else None
        rows.append({"x": int(round(recs["x"][i] / WINDOW_UM)), "y": int(round(recs["y"][i] / WINDOW_UM)),
                     "sharpness": cc["sharpness"], "peak": peak.tolist(), "neighbour_median": None if gap is None else m.tolist(),
                     "gap_um": gap})
    return {"n_measured": int(usable.sum()), "n_inconclusive": int((state == INCONCLUSIVE).sum()), "windows": rows,
            "centres": [[int(round(x / WINDOW_UM)), int(round(y / WINDOW_UM)), int(s)] for x, y, s in zip(recs["x"], recs["y"], state)]}


def run_section(args):
    key, frames = args
    layer_id, sid = key.split("/")
    ctx = _context(layer_id, sid, frames)
    mask = TissueMask.load(ctx["tissue"])
    cells, nuclei = ctx["cells"], ctx["nuclei"]
    rng = np.random.default_rng(SEED + sum(map(ord, key)))
    land = lambda c, n: n if n is not None and len(n) else c
    out = {"section": key, "scenarios": []}
    with open_pyramid(ctx["image"]) as pyr:
        out["scenarios"].append({"tag": "base", **_retest(pyr, land(cells, nuclei), mask)})
        for t in range(BLOCK_TRIALS):
            box = _block_box(mask, rng, BLOCK_SHARE)
            sh = np.array([100.0, 0.0])
            c = cells + sh * _in_box(cells, box)[:, None]
            n = None if nuclei is None else nuclei + sh * _in_box(nuclei, box)[:, None]
            r = _retest(pyr, land(c, n), mask)
            ref = land(c, n)
            inside = _in_box(np.array([[(w["x"] + 0.5) * WINDOW_UM, (w["y"] + 0.5) * WINDOW_UM] for w in r["windows"]]).reshape(-1, 2), box)
            for w, flag in zip(r["windows"], inside):
                w["in_block"] = bool(flag)
            out["scenarios"].append({"tag": f"block100_{t}", **r})
        ref = land(cells, nuclei)
        x0 = float(np.max(ref[:, 0]) + np.min(ref[:, 0]))
        flip = lambda p: None if p is None else np.c_[x0 - p[:, 0], p[:, 1]]
        out["scenarios"].append({"tag": "null_mirrored", **_retest(pyr, land(flip(cells), flip(nuclei)), mask)})
    other = next(k for k in SECTIONS if k.split("/")[1] != sid)
    octx = _context(*other.split("/"), frames)
    with open_pyramid(octx["image"]) as opyr:
        omask = TissueMask.load(octx["tissue"])
        out["scenarios"].append({"tag": "null_other_image", **_retest(opyr, land(cells, nuclei), omask)})
    return out


def summarize(folder, path):
    rows = []
    for f in sorted(glob.glob(str(Path(folder) / "*.json"))):
        d = json.load(open(f))
        for sc in d["scenarios"]:
            tag = sc["tag"].split("_")[0] if sc["tag"].startswith("block") else sc["tag"]
            rows += [(tag, w) for w in sc["windows"]]
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["scenario", "tolerance_um", "min_sharpness", "inconclusive_windows", "no_neighbour_reference", "accepted"])
        for tag in ("base", "block100", "null_mirrored", "null_other_image"):
            sel = [x for t, x in rows if t == tag]
            for tol in (2.0, 3.0, 5.0):
                for sharp in (0, 5, 8):
                    acc = sum(1 for x in sel if x["sharpness"] >= sharp and x["gap_um"] is not None and x["gap_um"] <= tol)
                    w.writerow([tag, tol, sharp, len(sel), sum(1 for x in sel if x["gap_um"] is None), acc])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--summarize", nargs=2, metavar=("FOLDER", "CSV"))
    ap.add_argument("--out", required=False)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--sections", nargs="*", default=list(SECTIONS))
    ap.add_argument("--frames", default=None)
    a = ap.parse_args()
    if a.summarize:
        summarize(*a.summarize)
        return
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with Pool(a.workers) as pool:
        for r in pool.imap_unordered(run_section, [(k, a.frames) for k in a.sections]):
            (out / (r["section"].replace("/", "_") + ".json")).write_text(json.dumps(r, default=float))
            print(r["section"], "done", file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
