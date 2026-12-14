import argparse, json, os, sys
import cv2
import numpy as np
import tifffile

OUT = "<work>/comparators/work/zenpair"
SRC = "<work>/comparators/work/zen"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("pair")
    p.add_argument("--fixed", required=True)
    p.add_argument("--moving", required=True)
    p.add_argument("--fixed-um-per-px", type=float, required=True)
    p.add_argument("--moving-um-per-px", type=float, required=True)
    p.add_argument("--landmarks", required=True)
    p.add_argument("--w-um", type=float, default=4.0)
    a = p.parse_args()
    lm = json.load(open(a.landmarks))
    if lm.get("grade") != "G3" or len(lm.get("pairs", [])) < 6:
        sys.exit("the pair needs at least six hand-placed landmark pairs of grade G3 in --landmarks; none are on disk")
    out = f"{OUT}/{a.pair}"
    os.makedirs(out, exist_ok=True)
    paths = {}
    for role, src, um in (("fixed", a.fixed, a.fixed_um_per_px), ("moving", a.moving, a.moving_um_per_px)):
        img = tifffile.imread(src)
        f = a.w_um / um
        small = cv2.resize(img, (int(round(img.shape[1] / f)), int(round(img.shape[0] / f))), interpolation=cv2.INTER_AREA)
        tifffile.imwrite(f"{out}/{role}.tif", small, photometric="rgb" if small.ndim == 3 else "minisblack", compression="zlib")
        paths[role] = {"path": f"{out}/{role}.tif", "um_per_px": um, "shape_hw": list(small.shape[:2])}
    json.dump({"id": a.pair, "set": "zenodo_20199229_consecutive", "section": a.pair, "w_um": a.w_um, "he": paths["fixed"]["path"],
               "mol": paths["moving"]["path"], "mol_kind": "he_consecutive", "fixed": paths["fixed"], "moving": paths["moving"],
               "reference": {"kind": "landmarks", "landmarks": a.landmarks, "grade": "G3", "n_pairs": len(lm["pairs"])}},
              open(f"{out}/inputs.json", "w"), indent=1)


main()
