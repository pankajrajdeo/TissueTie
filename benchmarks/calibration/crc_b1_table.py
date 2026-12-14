"""What stops a dense window of the development pair crc_P1 from being read: per layer-density tercile, the report windows'
measurement states and reasons, and the H&E nucleus detector's recall, precision and median centroid error against the
Xenium nucleus centroids, under a similarity fitted to 10x's eight keypoints. Only crc_P1 is used."""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from crc_detector import D, HE_UM, PRE, UM, XE_UM, scores, similarity  # noqa: E402


def reason_class(state, reason):
    if state == 2:
        return "measured"
    if reason.startswith("Ambiguous"):
        return "ambiguous"
    if reason.startswith("No clear agreement"):
        return "no_agreement"
    if reason.startswith("Too few"):
        return "too_few_landmarks"
    return reason[:30] or "other"


def centroid_error(found, layer, tol=3.0):
    from scipy import spatial

    if len(found) == 0 or len(layer) == 0:
        return np.nan
    d = spatial.cKDTree(found).query(layer)[0]
    return float(np.median(d[d <= tol])) if (d <= tol).any() else np.nan


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--detail", default="")
    ap.add_argument("--fixed-gates", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    from tissuetie import align, offsets
    from tissuetie.propose import nucleus_density as nd

    if a.fixed_gates:
        offsets.gates_for = lambda spacing: offsets.GATES_UM
    from tissuetie.pyramid import open_pyramid
    from tissuetie.tissue import POROUS, find_tissue
    from tissuetie.transforms import apply_transform

    lm = pd.read_csv(D / f"{PRE}_he_imagealignment.csv")
    m = similarity(lm[["fixedX", "fixedY"]].to_numpy(float) * XE_UM, lm[["alignmentX", "alignmentY"]].to_numpy(float) * HE_UM)
    nb = pd.read_parquet(D / "nucleus_boundaries.parquet")
    nimg = apply_transform({"matrix": m.tolist()}, nb.groupby("cell_id")[["vertex_x", "vertex_y"]].mean().to_numpy(float))
    rows = []
    with open_pyramid(D / f"{PRE}_he_image.ome.tif") as pyr:
        tissue = find_tissue(pyr, POROUS)
        windows = align.tissue_windows(tissue, nd.REPORT)
        recs = align.window_records(pyr, nimg, windows)
        print(json.dumps({"neighbour_test": recs["neighbour_test"], "retest": recs.get("retest")}))
        for x0, y0, st, rs, npts, how, err in zip(recs["x"], recs["y"], recs["state"], recs["reason"], recs["n_points"], recs["method"], recs["err"]):
            ln = nimg[(nimg[:, 0] >= x0) & (nimg[:, 0] < x0 + nd.WINDOW_UM) & (nimg[:, 1] >= y0) & (nimg[:, 1] < y0 + nd.WINDOW_UM)]
            img = np.asarray(pyr.read_um(x0, y0, nd.WINDOW_UM, nd.WINDOW_UM, int(nd.WINDOW_UM / UM), int(nd.WINDOW_UM / UM))[..., :3],
                             dtype=np.uint8)
            ours = nd.detect_nuclei(img, UM) * UM + [x0, y0]
            rec, prec = scores(ours, ln)
            rows.append({"x": int(round(x0 / nd.WINDOW_UM)), "y": int(round(y0 / nd.WINDOW_UM)), "layer": len(ln), "detected": len(ours),
                         "state": int(st), "class": reason_class(int(st), rs), "recall": rec, "precision": prec,
                         "centroid_um": centroid_error(ours, ln), "method": how if int(st) == 2 else "", "offset_um": float(err) if int(st) == 2 else np.nan})
    f = pd.DataFrame(rows)
    f["tercile"] = pd.qcut(f.layer, 3, labels=["low", "middle", "top"])
    if a.detail:
        f.to_csv(a.detail, sep="\t", index=False)
    table = []
    for t, g in f.groupby("tercile", observed=True):
        row = {"tercile": t, "windows": len(g), "layer_median": float(g.layer.median()), "layer_range": f"{g.layer.min()}-{g.layer.max()}",
               "detected_per_layer": round(float((g.detected / g.layer.clip(lower=1)).median()), 3),
               "recall": round(float(g.recall.median()), 3), "precision": round(float(g.precision.median()), 3),
               "centroid_um": round(float(g.centroid_um.median()), 3)}
        for c in ("measured", "ambiguous", "no_agreement", "too_few_landmarks"):
            row[c] = int((g["class"] == c).sum())
        for m in ("first_read", "gate_ladder", "multi_scale"):
            row[m] = int((g["method"] == m).sum())
            row[m + "_offset_median_um"] = round(float(g.loc[g["method"] == m, "offset_um"].median()), 3) if (g["method"] == m).any() else None
        table.append(row)
    pd.DataFrame(table).to_csv(out / "b1_table.tsv", sep="\t", index=False)
    print(pd.DataFrame(table).to_string(index=False))
    (out / "b1_table.json").write_text(json.dumps(table, indent=1))


if __name__ == "__main__":
    main()
