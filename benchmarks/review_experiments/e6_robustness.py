"""Q7: robustness and resources with the package's own run() on synthetic H&E (tests/synthetic_histology.py).
Output: results/review_experiments/e6_robustness.json"""
import json
import resource
import sys
import time

from common import *
from synthetic_histology import _section_image
from tissuetie.propose.run import Task, run
from tissuetie.pyramid import PlainImage
from tissuetie.settings import Settings
from tissuetie.tissue import POROUS, find_tissue

UM = 0.5
ident = {"matrix": np.eye(3).tolist()}


def rss_mb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6


def case(name, img, layer, nuclei=None, start=ident, um=UM):
    t0 = time.time()
    try:
        pyr = PlainImage(img, um)
        tissue = find_tissue(pyr, POROUS)
        task = Task(pyr, tissue, layer, nuclei if nuclei is not None else layer, start, "fit", "same_section", "cells", Settings())
        r = run(task)
        res = r["result"]
        return {"case": name, "seconds": round(time.time() - t0, 1), "peak_rss_mb_so_far": round(rss_mb()), "tissue_px": int(tissue.mask.sum()),
                "tier": res.get("tier"), "kept": r["kept"], "residual_p90_um": res.get("residual_p90_um"),
                "n_landmarks": res.get("n_landmarks"), "landmarks": res.get("landmarks"), "needs_review": r["needs_review"],
                "nucleus_measured": (res.get("nucleus") or {}).get("measured"), "nucleus_reason": (res.get("nucleus") or {}).get("reason"),
                "cells_n_windows": (res.get("cells") or {}).get("n_windows")}
    except Exception as exc:
        return {"case": name, "error": f"{type(exc).__name__}: {exc}"[:300], "seconds": round(time.time() - t0, 1)}


rng = np.random.default_rng(5)
W, H = 1600, 1400
img, tissue, cells = _section_image(rng, W, H, UM, (W * UM * 0.4, H * UM * 0.55, 90.0))
out = []
out.append(case("baseline aligned, identity start", img, cells))
out.append(case("layer shifted 6 um", img, cells + [6.0, 0.0]))
out.append(case("layer shifted 30 um", img, cells + [0.0, 30.0]))
out.append(case("layer shifted 200 um", img, cells + [200.0, 0.0]))
out.append(case("blank white image (empty tissue mask)", np.full((H, W, 3), 245, np.uint8), cells))
out.append(case("layer of 50 points", img, cells[rng.choice(len(cells), 50, replace=False)]))
out.append(case("layer of 300 points", img, cells[rng.choice(len(cells), 300, replace=False)]))
rgba = np.dstack([img, np.full(img.shape[:2], 255, np.uint8)])
out.append(case("RGBA image", rgba, cells))
a16 = (img.astype(np.uint16) * 257)
out.append(case("16-bit RGB image (values 0..65535)", a16, cells))
a16b = img.astype(np.uint16)
out.append(case("16-bit RGB image holding 0..255 values", a16b, cells))
# three pieces side by side, the layer covering only the middle one
big = np.full((H, 3 * W + 400, 3), 245, np.uint8)
imgs, cl = [], []
for k in range(3):
    im, _, c = _section_image(np.random.default_rng(10 + k), W, H, UM, (W * UM * 0.4, H * UM * 0.55, 90.0))
    big[:, k * (W + 200):k * (W + 200) + W] = im
    cl.append(c + [k * (W + 200) * UM, 0.0])
out.append(case("three pieces on the slide, layer covers the middle piece only", big, cl[1]))
out.append(case("three pieces on the slide, layer covers the middle piece but start is off by 30 um", big, cl[1] + [30.0, 0.0]))
# the same layer, mirrored start
out.append(case("aligned layer but start frame is the mirror image (flip x)", img, cells * [-1, 1] + [W * UM, 0.0]))
json.dump(out, open(RESULTS / "e6_robustness.json", "w"), indent=1)
for o in out:
    print(o)
