"""Recall of the image nucleus detector against the layer's nuclei on stored LungChat sections (positions only), at the
stored resolution and with the section resampled to 0.5 um per pixel (box filter, JPEG), by window. Also detections per
mm2 on in-tissue windows without any layer point. Run from LungChat's root as inconclusive.py:
LUNGCHAT_DATA_ROOT=$PWD/.build-data/data_root LUNGCHAT_DEPLOYMENT=lungmap PYTHONPATH=src:src/api:<TissueTie>/src
python <TissueTie>/benchmarks/calibration/detector.py --out FILE --frames DIR [--sections ...] [--detector package|global_threshold]"""
import argparse
import csv
import io
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).parent))
from real_sections import _context  # noqa: E402

from tissuetie import align  # noqa: E402
from tissuetie.propose import nucleus_density as nd  # noqa: E402
from tissuetie.propose.nucleus_density import NUCLEUS_UM_PER_PX, WINDOW_UM  # noqa: E402
from tissuetie.pyramid import open_pyramid  # noqa: E402
from tissuetie.stain import FeatureSettings, hed  # noqa: E402
from tissuetie.tissue import PADDING, TissueMask, dilate, erode  # noqa: E402

TUNE = ("xenium/VUILD78LA", "xenium/VUHD069", "xenium/VUILD102LA")
REPORT_SECTIONS = ("xenium/VUILD78MA", "xenium/VUILD105MA2", "xenium/VUHD095", "xenium/THD0008", "xenium/TILD080LA",
                   "xenium/VUHD090")
N_WINDOWS, N_EMPTY, GATE_UM = 60, 40, 4.0


def _half_res(img: np.ndarray) -> np.ndarray:
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, "JPEG", quality=60)
    return np.asarray(Image.open(buf).convert("RGB"))


def windows_of(mask, layer, rng):
    cell = np.floor(layer / WINDOW_UM).astype(int)
    keys, counts = np.unique(cell, axis=0, return_counts=True)
    have = {tuple(k): c for k, c in zip(keys, counts)}
    tissue = [(round(x / WINDOW_UM), round(y / WINDOW_UM)) for x, y in align.tissue_windows(mask)]
    full = [k for k in tissue if have.get(k, 0) >= 20]
    empty = [k for k in tissue if have.get(k, 0) == 0]
    pick = lambda a, n: [a[i] for i in sorted(rng.choice(len(a), min(n, len(a)), replace=False))] if a else []
    return pick(full, N_WINDOWS), pick(empty, N_EMPTY)


def section_rows(key, frames, detector, sink):
    layer_id, sid = key.split("/")
    ctx = _context(layer_id, sid, frames)
    mask = TissueMask.load(ctx["tissue"])
    pts = np.asarray(ctx["nuclei"] if ctx["nuclei"] is not None else ctx["cells"], float)
    rng = np.random.default_rng(20261213 + sum(map(ord, key)))
    full, empty = windows_of(mask, pts, rng)
    um = NUCLEUS_UM_PER_PX
    out = []
    with open_pyramid(ctx["image"]) as pyr:
        n_px = int(WINDOW_UM / um)
        for kind, wins in (("layer", full), ("empty", empty)):
            for cx, cy in wins:
                x0, y0 = cx * WINDOW_UM, cy * WINDOW_UM
                base = pyr.read_um(x0, y0, WINDOW_UM, WINDOW_UM, n_px, n_px)
                for res, img in (("native", base), ("half_res", _half_res(base))):
                    det = detector(img, um, pyr) * um + [x0, y0]
                    sel = ((pts >= [x0, y0]) & (pts < [x0 + WINDOW_UM, y0 + WINDOW_UM])).all(axis=1)
                    lp = pts[sel]
                    row = {"section": key, "kind": kind, "x": cx, "y": cy, "res": res, "n_layer": len(lp), "n_det": len(det),
                           "white_share": round(float((img.min(axis=-1) > 215).mean()), 3)}
                    if len(lp) and len(det):
                        d_l = cKDTree(det).query(lp)[0]
                        d_d = cKDTree(lp).query(det)[0]
                        row["recall"] = round(float((d_l <= GATE_UM).mean()), 3)
                        row["precision"] = round(float((d_d <= GATE_UM).mean()), 3)
                    elif len(lp):
                        row["recall"], row["precision"] = 0.0, np.nan
                    row["det_per_mm2"] = round(len(det) / (WINDOW_UM / 1000) ** 2, 0)
                    row["ratio"] = round(len(det) / max(len(lp), 1), 3) if len(lp) else np.nan
                    out.append(row)
    sink.extend(out)


def global_threshold(img, um, pyr, s=FeatureSettings()):
    h = hed(img)[..., 0]
    h[img.max(axis=-1) <= PADDING] = 0
    m = ndimage.gaussian_filter(h, s.smooth_um / um) > s.h_threshold
    r = s.open_um / um
    m = dilate(erode(m, r), r)
    lab, n = ndimage.label(m)
    if n == 0:
        return np.zeros((0, 2))
    area = np.bincount(lab.ravel())[1:] * um ** 2
    keep = np.flatnonzero((area >= s.min_nucleus_um2) & (area <= 4 * s.nucleus_um2)) + 1
    if len(keep) == 0:
        return np.zeros((0, 2))
    return (np.array(ndimage.center_of_mass(m, lab, keep)) + 0.5)[:, ::-1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--frames", required=True)
    ap.add_argument("--sections", nargs="*", default=list(TUNE + REPORT_SECTIONS))
    ap.add_argument("--detector", default="package", choices=["package", "global_threshold"])
    a = ap.parse_args()
    detector = {"package": lambda img, um, pyr: nd.detect_nuclei(img, um), "global_threshold": global_threshold}[a.detector]
    rows = []
    for k in a.sections:
        section_rows(k, a.frames, detector, rows)
        print(k, len(rows), flush=True)
    fields = list(dict.fromkeys(f for r in rows for f in r))
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
