import json
import os
import sys

import numpy as np

CMP = "<work>/comparators"
V45 = "<work>/validation/V45"
SECTION = "heart"


def main():
    src = json.load(open(f"{CMP}/work/xen/{SECTION}/inputs.json"))
    out = f"{V45}/v5/inputs/{SECTION}"
    os.makedirs(out, exist_ok=True)
    z = np.load(src["reference"]["points_npz"])
    image_um = np.asarray(z["image_um"], float)
    np.savez(f"{out}/points.npz", layer_um=image_um, image_um=image_um)
    inp = dict(src)
    inp.update({"set": "known_answer", "mol": src["he"], "mol_kind": "brightfield", "mol_shape_hw": src["he_shape_hw"],
                "mol_px_um": src["he_px_um"], "layer_extent_um": src["image_extent_um"],
                "reference": {"kind": "points_npz", "points_npz": f"{out}/points.npz", "n_points": int(len(image_um)),
                              "n_points_total": int(len(image_um)),
                              "source": "the fixed image's own landmark positions; the moving image is the fixed image"}})
    inp.pop("native", None)
    json.dump(inp, open(f"{out}/inputs.json", "w"), indent=1)
    print(out, len(image_um), "points", file=sys.stdout)


if __name__ == "__main__":
    main()
