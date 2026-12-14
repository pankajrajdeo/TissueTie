"""The image route on the development pair crc_P1 at several working resolutions: matches and inliers per orientation and the
placement error at 10x's eight keypoints. Only crc_P1 is used."""
import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

D = Path("<benchmark_archive>/sets/crc_P1")
PRE = "Xenium_V1_Human_Colon_Cancer_P1_CRC_Add_on_FFPE"
HE_UM, XE_UM = 0.2737768, 0.2125


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--settings", default="1200:3200,2400:4800,4800:6400")
    ap.add_argument("--scale", choices=("log", "linear"), default="log")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    from tissuetie.propose import image_features as feat, reference_reader
    from tissuetie.propose.base import FLUORESCENCE, Reference
    from tissuetie.pyramid import open_pyramid
    from tissuetie.transforms import apply_transform

    lm = pd.read_csv(D / f"{PRE}_he_imagealignment.csv")
    layer_lm, image_lm = lm[["fixedX", "fixedY"]].to_numpy(float) * XE_UM, lm[["alignmentX", "alignmentY"]].to_numpy(float) * HE_UM
    if a.scale == "linear":
        def linear(plane):
            lo, hi = np.percentile(plane.astype(np.float32), [0.5, 99.5])
            return np.clip((plane.astype(np.float32) - lo) / max(hi - lo, 1e-6) * 255.0, 0, 255).astype(np.uint8)

        reference_reader.log_scaled = linear
    image, reduction = reference_reader.read(D / "morphology_focus_0000.ome.tif")
    ref = Reference(image, XE_UM * reduction, FLUORESCENCE, (0.0, 0.0), "morphology")
    pyr = open_pyramid(D / f"{PRE}_he_image.ome.tif")
    info = {"reference_shape": list(image.shape), "reference_um_per_px": ref.um_per_px, "reduction": reduction,
            "he_extent_um": [pyr.width * pyr.um_per_px, pyr.height * pyr.um_per_px],
            "reference_extent_um": list(ref.extent_um), "reference_dtype_p": [float(np.percentile(image, q)) for q in (1, 50, 99)]}
    print(json.dumps(info), flush=True)
    results = []
    for spec in a.settings.split(","):
        s, w = (int(v) for v in spec.split(":"))
        feat.SEARCH_MAX_PX, feat.WORK_MAX_PX = s, w
        t0 = time.time()
        m = feat.match(ref, pyr)
        row = {"search_px": s, "work_px": w, "wall_s": round(time.time() - t0, 1), "matched": m is not None}
        if m is not None:
            row |= {"orientation": m.orientation, "polarity": m.polarity, "work_um": round(m.work_um, 3), "n_matches": int(len(m.layer_um)),
                    "tried": [{k: t[k] for k in ("orientation", "polarity", "matches", "inliers")} for t in m.tried if "stage" not in t],
                    "ambiguity": m.ambiguity}
            cands = feat.fit_candidates(m)
            for c in cands:
                rec = {"matrix": c.transform["matrix"]}
                d = np.hypot(*(np.asarray(apply_transform(rec, layer_lm)) - image_lm).T)
                row[c.name] = {"median_um": round(float(np.median(d)), 2), "p90_um": round(float(np.percentile(d, 90)), 2),
                               "n_inliers": c.evidence["n_inliers"], "fit_p90_um": c.evidence["fit_residual_p90_um"]}
        else:
            ts = []
            row["note"] = "no orientation reached the minimum inliers"
        results.append(row)
        print(json.dumps(row)[:1500], flush=True)
    (out / "match.json").write_text(json.dumps({"info": info, "results": results}, indent=1, default=str))


if __name__ == "__main__":
    main()
