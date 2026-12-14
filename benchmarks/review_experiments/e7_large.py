"""Q7: time and peak memory on the largest synthetic case that fits: 6000 x 6000 px at 0.5 um (9 mm2), ~50k layer points.
Output: results/review_experiments/e7_large.json"""
import json
import resource
import time

from common import *
from synthetic_histology import _section_image
from tissuetie.propose.run import Task, run
from tissuetie.pyramid import PlainImage
from tissuetie.settings import Settings
from tissuetie.tissue import POROUS, find_tissue

UM, W, H = 0.5, 6000, 6000
rng = np.random.default_rng(3)
t0 = time.time()
img, _, cells = _section_image(rng, W, H, UM, (W * UM * 0.4, H * UM * 0.55, 200.0))
t_gen = time.time() - t0
rss = lambda: resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6
m_gen = rss()
res = {"image_px": [H, W], "n_layer_points": int(len(cells)), "generate_s": round(t_gen, 1), "rss_mb_after_generate": round(m_gen)}
for name, layer in (("aligned", cells), ("shifted 30 um", cells + [0.0, 30.0])):
    t0 = time.time()
    pyr = PlainImage(img, UM)
    t_pyr = time.time() - t0
    tissue = find_tissue(pyr, POROUS)
    t_tis = time.time() - t0
    r = run(Task(pyr, tissue, layer, layer, {"matrix": np.eye(3).tolist()}, "fit", "same_section", "cells", Settings()))
    res[name] = {"plainimage_s": round(t_pyr, 1), "to_tissue_s": round(t_tis, 1), "total_s": round(time.time() - t0, 1),
                 "peak_rss_mb": round(rss()), "tier": r["result"]["tier"], "kept": r["kept"], "n_landmarks": r["result"].get("n_landmarks")}
    print(name, res[name], flush=True)
json.dump(res, open(RESULTS / "e7_large.json", "w"), indent=1)
print(res)
