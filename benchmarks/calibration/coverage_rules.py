"""Window states of the three pools (fit, select, report) for the planted tests on stored LungChat sections, with the image
nuclei detected in each window and the share of the layer on tissue, so that rules about unread windows can be evaluated
offline (`results/measurement_calibration/coverage_rules.json`). The tissue store is never written. Run from LungChat's
root as real_sections.py, with --frames naming the dry run whose frames are the base."""
import argparse
import json
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from real_sections import BLOCK_SHARE, BLOCK_TRIALS, SECTIONS, SEED, _block_box, _context, _in_box  # noqa: E402

from tissuetie import align  # noqa: E402
from tissuetie.propose.nucleus_density import FIT, REPORT, SELECT, WINDOW_UM, _he_nuclei  # noqa: E402
from tissuetie.offsets import SEARCH_UM  # noqa: E402
from tissuetie.pyramid import open_pyramid  # noqa: E402
from tissuetie.settings import Settings  # noqa: E402
from tissuetie.tissue import TissueMask  # noqa: E402


def _nuclei_in(pyr, x, y):
    x0, y0 = x * WINDOW_UM, y * WINDOW_UM
    n = _he_nuclei(pyr, x0, y0, SEARCH_UM)
    return int(((n >= [x0, y0]) & (n < [x0 + WINDOW_UM, y0 + WINDOW_UM])).all(axis=1).sum())


def _scenario(pyr, mask, cells, nuclei, ctx, settings, tag):
    out = {"tag": tag, "parts": {}}
    for name, part in (("fit", FIT), ("select", SELECT), ("report", REPORT)):
        r = align.measure(pyr, cells, nuclei, mask, pairing=ctx["pairing"], unit=ctx["unit"], settings=settings, part=part,
                          outline=False)
        nuc = r["nucleus"] or r["cells"]
        wm = nuc["window_map"]
        out["parts"][name] = {"windows": [[w["x"], w["y"], w["state"], w["n_points"], _nuclei_in(pyr, w["x"], w["y"])
                                           if w["state"] != "measured" else -1, w.get("passed_nucleus_level", False)]
                                          for w in wm]}
        if name == "report":
            out["report"] = {"tier": r["tier"], "n_measured": nuc["n_measured"], "n_inconclusive": nuc["n_inconclusive"],
                             "passed_nucleus": nuc["passed_share_nucleus_level"], "passed_tissue": nuc["passed_share_tissue_level"],
                             "covered_share": nuc["covered_share"]}
    on = align.tissue_residual(nuclei if nuclei is not None else cells, mask)
    out["share_on_tissue"] = on.get("share_on_tissue")
    return out


def run_section(args):
    key, frames, base_only = args
    layer_id, sid = key.split("/")
    ctx = _context(layer_id, sid, frames)
    settings = Settings()
    mask = TissueMask.load(ctx["tissue"])
    cells, nuclei = ctx["cells"], ctx["nuclei"]
    rng = np.random.default_rng(SEED + sum(map(ord, key)))
    res = {"section": key, "scenarios": []}
    with open_pyramid(ctx["image"]) as pyr:
        res["scenarios"].append(_scenario(pyr, mask, cells, nuclei, ctx, settings, "base"))
        if base_only:
            return res
        for mag in (15.0, 100.0):
            for t in range(BLOCK_TRIALS):
                box = _block_box(mask, rng, BLOCK_SHARE)
                sh = np.array([mag, 0.0])
                c = cells + sh * _in_box(cells, box)[:, None]
                n = None if nuclei is None else nuclei + sh * _in_box(nuclei, box)[:, None]
                res["scenarios"].append(_scenario(pyr, mask, c, n, ctx, settings, f"block{int(mag)}_{t}"))
        ref = nuclei if nuclei is not None else cells
        x0 = float(np.max(ref[:, 0]) + np.min(ref[:, 0]))
        flip = lambda p: None if p is None else np.c_[x0 - p[:, 0], p[:, 1]]
        res["scenarios"].append(_scenario(pyr, mask, flip(cells), flip(nuclei), ctx, settings, "null_mirrored"))
    other = next(k for k in SECTIONS if k.split("/")[1] != sid)
    octx = _context(*other.split("/"), frames)
    with open_pyramid(octx["image"]) as opyr:
        omask = TissueMask.load(octx["tissue"])
        res["scenarios"].append(_scenario(opyr, omask, cells, nuclei, ctx, settings, "null_other_image"))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--sections", nargs="*", default=list(SECTIONS))
    ap.add_argument("--frames", default=None)
    ap.add_argument("--base-only", action="store_true")
    ap.add_argument("--all-from-frames", action="store_true", help="every section of the --frames dry run that has nuclei")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with Pool(a.workers) as pool:
        keys = a.sections
        if a.all_from_frames:
            keys = [f"{p.parent.name}/{p.stem}" for p in sorted(Path(a.frames).glob("*/*.json")) if p.parent.name != "visium"]
        for r in pool.imap_unordered(run_section, [(k, a.frames, a.base_only) for k in keys]):
            (out / (r["section"].replace("/", "_") + ".json")).write_text(json.dumps(r, default=float))
            print(r["section"], "done", file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
