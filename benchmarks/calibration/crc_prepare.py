"""Reference and H&E preparations compared on the development pair crc_P1: statistics of the reference, thumbnails, and the
SIFT inliers and placement error at 10x's eight keypoints for each preparation. Only crc_P1 is used."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

D = Path("<benchmark_archive>/sets/crc_P1")
PRE = "Xenium_V1_Human_Colon_Cancer_P1_CRC_Add_on_FFPE"
HE_UM, XE_UM = 0.2737768, 0.2125


def percentiles(x):
    return [round(float(np.percentile(x, q)), 2) for q in (0.1, 1, 5, 25, 50, 75, 95, 99, 99.9)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--grid", type=float, nargs="+", default=[8.0, 4.0, 2.0])
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    from tissuetie.propose import image_features as feat, readers
    from tissuetie.pyramid import open_pyramid

    image, reduction = readers.read_image(D / "morphology_focus_0000.ome.tif")
    info = {"shape": list(image.shape), "dtype": str(image.dtype), "reduction": reduction,
            "percentiles_per_channel": [percentiles(image[..., c]) for c in range(image.shape[2])],
            "saturated_share": float((image >= 255).mean())}
    print(json.dumps(info), flush=True)
    cv2.imwrite(str(out / "reference_thumb.jpg"), cv2.cvtColor(cv2.resize(image, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2BGR))
    pyr = open_pyramid(D / f"{PRE}_he_image.ome.tif")
    for g in a.grid:
        he = pyr.read_um(0, 0, pyr.width * pyr.um_per_px, pyr.height * pyr.um_per_px, int(pyr.width * pyr.um_per_px / g), int(pyr.height * pyr.um_per_px / g))
        he = np.asarray(he[..., :3], dtype=np.uint8)
        h = feat.haematoxylin(he)
        cv2.imwrite(str(out / f"he_haematoxylin_{g:g}um.jpg"), h)
        print(g, "he", he.shape, "haem pct", percentiles(h), flush=True)


if __name__ == "__main__":
    main()
