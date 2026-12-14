"""Acceptance checks of the measurement on stored LungChat sections, read through LungChat's read-only adapters (the
tissue store is never written). For each (layer, section) the stored frame is the base; the layer is then moved by a
planted global shift, by a planted block, mirrored, or paired with another section's image, and measured with the
package's own `align.measure` (report windows, default settings).
Without --frames the base is the stored frame; with it, the frame a dry run chose. Run (from LungChat's root): LUNGCHAT_DATA_ROOT=$PWD/.build-data/data_root LUNGCHAT_DEPLOYMENT=lungmap
PYTHONPATH=src:src/api:<TissueTie>/src python <TissueTie>/benchmarks/calibration/real_sections.py --out DIR [--workers N]
[--sections layer/section ...] [--frames DIR]"""
import argparse
import json
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from tissuetie import align
from tissuetie.propose.nucleus_density import REPORT
from tissuetie.pyramid import open_pyramid
from tissuetie.settings import Settings
from tissuetie.tissue import TissueMask
from tissuetie.transforms import apply_transform

SECTIONS = ("xenium/TILD049MA", "xenium/VUILD96MA", "xenium/VUILD106MA", "xenium/TILD080LA", "xenium/VUHD090",
            "xenium/THD0011", "xenium/VUILD102MA", "xenium/VUILD105MA1", "xenium_matched/TILD113LA")
SHIFTS = (0.0, 3.0, 5.0, 10.0, 25.0)
BLOCK_SHIFTS = (15.0, 100.0)
BLOCK_SHARE = 0.2
BLOCK_TRIALS = 5
SEED = 20261211


def _context(layer_id: str, sid: str, frames: str | None = None):
    from lungchat import deployment
    from lungchat.ingest.histology import pipeline
    from lungchat.ingest.histology.align import layer_transform
    from lungchat.ingest.histology.align_command import _selected, _store
    from lungchat.ingest.histology.correct import WORK, _points
    from lungchat.ingest.histology.command import _description

    d = _description("LungMAP")
    primary = pipeline._primary_image(d)
    store = _store(d, None)
    secs, lays = _selected(d, [sid], [layer_id])
    s, layer = secs[0], lays[0]
    m, _ = layer_transform(d, layer, s)
    if frames:
        found = json.loads((Path(frames) / layer_id / f"{sid}.json").read_text())
        m = {k: found[k] for k in ("matrix", "base_matrix", "warp", "post") if found.get(k) is not None}
    xy, nuclei = _points({"d": d, "layer": layer, "section": s, "image": primary, "store": store})
    work = store.path / WORK / sid / primary.id
    return {"image": str(store.image_path(sid, primary.id)), "tissue": str(work / "tissue.npz"),
            "cells": apply_transform(m, xy), "nuclei": apply_transform(m, nuclei) if nuclei is not None else None,
            "pairing": layer.pairing, "unit": layer.unit}


def _tier(pyr, mask, cells, nuclei, ctx, settings):
    r = align.measure(pyr, cells, nuclei, mask, pairing=ctx["pairing"], unit=ctx["unit"], settings=settings, part=REPORT,
                      outline=False)
    nuc = r["nucleus"] or r["cells"] or {}
    m = r["measurement"]
    wm = [w for w in m.get("window_map", []) if w["state"] == "measured"]
    off = np.array([w["offset_um"] for w in wm], float).reshape(-1, 2)
    return {"tier": r["tier"], "median_offset_um": [float(v) for v in np.median(off, axis=0)] if len(off) else None,
            "n_windows": m.get("n_windows"), "n_measured": m.get("n_measured"), "n_inconclusive": m.get("n_inconclusive"),
            "covered_share": m.get("covered_share"), "inconclusive_share": m.get("inconclusive_share"),
            "passed_nucleus": (m.get("passed_share") or {}).get("nucleus_level"),
            "passed_tissue": (m.get("passed_share") or {}).get("tissue_level"),
            "p90": (m.get("registration_error_um") or {}).get("p90"), "neighbour_test": m.get("neighbour_test"),
            "n_resolved": m.get("n_resolved_by_neighbours"), "reason": m.get("reason"),
            "resolved_windows": [{"x": w["x"], "y": w["y"], "offset_um": w["offset_um"]} for w in m.get("window_map", [])
                                 if w["resolved_by_neighbours"]]}


def _block_box(mask: TissueMask, rng: np.random.Generator, share: float) -> tuple[np.ndarray, np.ndarray]:
    half = align.WINDOW_UM / 2
    centres = np.array(align.tissue_windows(mask), float) + half
    c = centres[rng.integers(len(centres))]
    d = np.abs(centres - c).max(axis=1)
    chosen = centres[d <= np.quantile(d, share)]
    return chosen.min(axis=0) - half, chosen.max(axis=0) + half


def _in_box(points: np.ndarray, box: tuple[np.ndarray, np.ndarray]) -> np.ndarray:
    return ((points >= box[0]) & (points <= box[1])).all(axis=1)


def run_section(args) -> dict:
    key, frames = args
    layer_id, sid = key.split("/")
    ctx = _context(layer_id, sid, frames)
    settings = Settings()
    mask = TissueMask.load(ctx["tissue"])
    cells, nuclei = ctx["cells"], ctx["nuclei"]
    rng = np.random.default_rng(SEED + sum(map(ord, key)))
    out = {"section": key, "shifts": {}, "blocks": [], "null": {}}
    with open_pyramid(ctx["image"]) as pyr:
        ref = nuclei if nuclei is not None and len(nuclei) else cells
        for dx in SHIFTS:
            sh = np.array([dx, 0.0])
            out["shifts"][str(dx)] = _tier(pyr, mask, cells + sh, None if nuclei is None else nuclei + sh, ctx, settings)
        for mag in BLOCK_SHIFTS:
            for t in range(BLOCK_TRIALS):
                box = _block_box(mask, rng, BLOCK_SHARE)
                sh = np.array([mag, 0.0])
                c = cells + sh * _in_box(cells, box)[:, None]
                n = None if nuclei is None else nuclei + sh * _in_box(nuclei, box)[:, None]
                out["blocks"].append({"shift_um": mag, "trial": t, "box": [box[0].tolist(), box[1].tolist()],
                                      **_tier(pyr, mask, c, n, ctx, settings)})
        x0 = float(np.max(ref[:, 0]) + np.min(ref[:, 0]))
        flip = lambda p: None if p is None else np.c_[x0 - p[:, 0], p[:, 1]]
        out["null"]["mirrored"] = _tier(pyr, mask, flip(cells), flip(nuclei), ctx, settings)
    other = next(k for k in SECTIONS if k.split("/")[1] != sid)
    octx = _context(*other.split("/"), frames)
    with open_pyramid(octx["image"]) as opyr:
        omask = TissueMask.load(octx["tissue"])
        out["null"]["other_image"] = _tier(opyr, omask, cells, nuclei, ctx, settings) | {"image_of": other}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--sections", nargs="*", default=list(SECTIONS))
    ap.add_argument("--frames", default=None, help="a dry-run folder (layer/section.json) whose chosen frames are the base")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with Pool(a.workers) as pool:
        for r in pool.imap_unordered(run_section, [(k, a.frames) for k in a.sections]):
            (out / (r["section"].replace("/", "_") + ".json")).write_text(json.dumps(r, indent=1, default=float))
            print(r["section"], "done", file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
