"""Q6: a candidate is kept only if its tier ranks above the start's, so a large improvement inside one tier is discarded.
Layer = nuclei with 1.5 um centroid noise (nucleus tier unreachable), shifted 7 um. Output: results/review_experiments/e11_keep_rule.json"""
import json

from common import *
from synthetic_histology import _section_image
from tissuetie.propose.run import Task, run
from tissuetie.pyramid import PlainImage
from tissuetie.settings import Settings
from tissuetie.tissue import POROUS, find_tissue

UM, W, H = 0.5, 1600, 1400
rng = np.random.default_rng(5)
img, _, cells = _section_image(rng, W, H, UM, (W * UM * 0.4, H * UM * 0.55, 90.0))
pyr = PlainImage(img, UM)
tissue = find_tissue(pyr, POROUS)
out = {}
for noise in (0.0, 1.5):
    layer = cells + rng.normal(0, noise, cells.shape) + [7.0, 0.0]
    r = run(Task(pyr, tissue, layer, layer, {"matrix": np.eye(3).tolist()}, "fit", "same_section", "cells", Settings()))
    s = r["search"] or {}
    out[f"centroid noise {noise} um, layer shifted 7 um"] = {
        "start_tier": r["first"]["tier"], "start_residual_p90_um": r["first"]["residual_p90_um"], "kept": r["kept"],
        "final_tier": r["result"]["tier"], "final_residual_p90_um": r["result"]["residual_p90_um"],
        "chosen": s.get("chosen"), "chosen_held_out": s.get("held_out"), "why_not": s.get("why_not")}
    print(out[f"centroid noise {noise} um, layer shifted 7 um"])
json.dump(out, open(RESULTS / "e11_keep_rule.json", "w"), indent=1, default=str)
