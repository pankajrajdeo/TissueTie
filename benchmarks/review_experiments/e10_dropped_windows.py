"""Q6: the cell-centroid check drops windows whose density cross-correlation has no clear peak (z < 4) instead of counting them as failures.
Half of the layer is exact and half is 100 um off (beyond the 40 um search). Output: results/review_experiments/e10_dropped_windows.json"""
import json

from common import *
from synthetic_histology import _section_image
from tissuetie.align import measure
from tissuetie.pyramid import PlainImage
from tissuetie.settings import Settings
from tissuetie.tissue import POROUS, find_tissue

UM, W, H = 0.5, 1600, 1400
rng = np.random.default_rng(5)
img, _, cells = _section_image(rng, W, H, UM, (W * UM * 0.4, H * UM * 0.55, 90.0))
pyr = PlainImage(img, UM)
tissue = find_tissue(pyr, POROUS)
out = {}
for name, frac_bad, off in (("all exact", 0.0, 0.0), ("40% of the layer 100 um off", 0.4, 100.0), ("60% of the layer 100 um off", 0.6, 100.0),
                            ("80% of the layer 100 um off", 0.8, 100.0), ("all of the layer 100 um off", 1.0, 100.0)):
    cut = np.quantile(cells[:, 0], 1 - frac_bad) if frac_bad < 1 else -1
    layer = cells.copy()
    layer[layer[:, 0] >= cut] += [0.0, off]
    r = measure(pyr, layer, None, tissue, pairing="same_section", unit="cells", settings=Settings(), windows="all", outline=False)
    c = r["cells"]
    out[name] = {"tier": r["tier"], "residual_p90_um": r["residual_p90_um"], "windows_used": c.get("n_windows"), "share_of_layer_off": frac_bad,
                 "n_points_measured": c.get("n_points"), "n_layer": int(len(layer)), "matched_share": c.get("matched_share"), "reason": c.get("reason")}
    print(name, out[name])
json.dump(out, open(RESULTS / "e10_dropped_windows.json", "w"), indent=1)
