"""What the measurement reads on the development pair crc_P1 under a transform fitted to 10x's eight keypoints: window states,
detected H&E nuclei per layer nucleus by window, and a contact sheet. Only crc_P1 is used."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

D = Path("<benchmark_archive>/sets/crc_P1")
PRE = "Xenium_V1_Human_Colon_Cancer_P1_CRC_Add_on_FFPE"
HE_UM, XE_UM = 0.2737768, 0.2125


def similarity(src, dst):
    ms, md = src.mean(0), dst.mean(0)
    a, b = src - ms, dst - md
    u, s, vt = np.linalg.svd(b.T @ a)
    d = np.sign(np.linalg.det(u @ vt))
    r = u @ np.diag([1, d]) @ vt
    scale = (s * [1, d]).sum() / (a ** 2).sum()
    m = np.eye(3)
    m[:2, :2] = scale * r
    m[:2, 2] = md - scale * r @ ms
    return m


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--windows", type=int, default=80)
    ap.add_argument("--only-sample", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    from tissuetie import align
    from tissuetie.propose import nucleus_density as nd
    from tissuetie.pyramid import open_pyramid
    from tissuetie.settings import Settings
    from tissuetie.tissue import POROUS, find_tissue
    from tissuetie.transforms import apply_transform

    lm = pd.read_csv(D / f"{PRE}_he_imagealignment.csv")
    layer_lm, image_lm = lm[["fixedX", "fixedY"]].to_numpy(float) * XE_UM, lm[["alignmentX", "alignmentY"]].to_numpy(float) * HE_UM
    m = similarity(layer_lm, image_lm)
    err = np.hypot(*(layer_lm @ m[:2, :2].T + m[:2, 2] - image_lm).T)
    rec = {"matrix": m.tolist()}
    cells = pd.read_parquet(D / "cells.parquet")
    cxy = cells[["x_centroid", "y_centroid"]].to_numpy(float)
    nb = pd.read_parquet(D / "nucleus_boundaries.parquet")
    nxy = nb.groupby("cell_id")[["vertex_x", "vertex_y"]].mean().to_numpy(float)
    pyr = open_pyramid(D / f"{PRE}_he_image.ome.tif")
    tissue = find_tissue(pyr, POROUS)
    cimg, nimg = apply_transform(rec, cxy), apply_transform(rec, nxy)
    info = {"similarity_scale": round(float(np.sqrt(abs(np.linalg.det(m[:2, :2])))), 5), "landmark_fit_median_um": round(float(np.median(err)), 3),
            "landmark_fit_max_um": round(float(err.max()), 3), "n_cells": len(cxy), "n_nuclei": len(nxy),
            "he_um_per_px": pyr.um_per_px, "image_um": [pyr.width * pyr.um_per_px, pyr.height * pyr.um_per_px],
            "tissue_share_of_image": round(float(tissue.mask.mean()), 4)}
    settings = Settings()
    windows = align.tissue_windows(tissue, nd.REPORT)
    pts = np.floor(nimg / nd.WINDOW_UM).astype(int)
    have = {(int(p[0]), int(p[1])) for p in pts}
    rng = np.random.default_rng(0)
    cand = [w for w in windows if (int(round(w[0] / nd.WINDOW_UM)), int(round(w[1] / nd.WINDOW_UM))) in have]
    pick = [cand[i] for i in sorted(rng.choice(len(cand), size=min(a.windows, len(cand)), replace=False))]
    rows, sheet = [], []
    for k, (x0, y0) in enumerate(pick):
        inwin = lambda xy: xy[(xy[:, 0] >= x0) & (xy[:, 0] < x0 + nd.WINDOW_UM) & (xy[:, 1] >= y0) & (xy[:, 1] < y0 + nd.WINDOW_UM)]
        ln, lc = inwin(nimg), inwin(cimg)
        he = inwin(nd._he_nuclei(pyr, x0, y0, 0.0))
        rows.append({"x": int(round(x0 / nd.WINDOW_UM)), "y": int(round(y0 / nd.WINDOW_UM)), "layer_nuclei": len(ln), "layer_cells": len(lc),
                     "he_detected": len(he), "he_per_layer_nucleus": round(len(he) / max(len(ln), 1), 3)})
        if k < 12:
            img = np.array(pyr.read_um(x0, y0, nd.WINDOW_UM, nd.WINDOW_UM, 480, 480)[..., :3], dtype=np.uint8, order='C', copy=True)
            s = 480 / nd.WINDOW_UM
            for p in (he - [x0, y0]) * s:
                cv2.circle(img, (int(p[0]), int(p[1])), 4, (0, 200, 0), 1)
            for p in (ln - [x0, y0]) * s:
                cv2.circle(img, (int(p[0]), int(p[1])), 6, (230, 0, 0), 1)
            cv2.putText(img, f"{len(ln)} layer, {len(he)} he", (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)
            sheet.append(img)
    if sheet:
        while len(sheet) % 4:
            sheet.append(np.full_like(sheet[0], 255))
        grid = np.vstack([np.hstack(sheet[i:i + 4]) for i in range(0, len(sheet), 4)])
        cv2.imwrite(str(out / "contact_sheet.jpg"), cv2.cvtColor(grid, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 85])
    frame = pd.DataFrame(rows)
    info["windows_sampled"] = len(rows)
    info["he_per_layer_nucleus_median"] = float(frame.he_per_layer_nucleus.median())
    info["he_per_layer_nucleus_quartiles"] = [float(frame.he_per_layer_nucleus.quantile(q)) for q in (0.25, 0.75)]
    info["layer_nuclei_per_window_median"] = float(frame.layer_nuclei.median())
    info["he_detected_per_window_median"] = float(frame.he_detected.median())
    frame.to_csv(out / "windows_sample.csv", index=False)
    (out / "info.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info))
    if a.only_sample:
        return
    for name, (c, n) in {"cells_only": (cimg, None), "nuclei": (cimg, nimg)}.items():
        r = align.measure(pyr, c, n, tissue, pairing="same_section", unit="cells", settings=settings, part=nd.REPORT, windows="all")
        mm = r["measurement"]
        wm = mm.get("window_map") or []
        res = {"tier": r["tier"], "covered_share": mm.get("covered_share"), "n_windows": mm.get("n_windows"),
               "n_measurable": mm.get("n_measurable"), "n_measured": mm.get("n_measured"), "n_inconclusive": mm.get("n_inconclusive"),
               "largest_unread_share": mm.get("largest_unread_share"), "passed_share": mm.get("passed_share"),
               "registration_error_um": mm.get("registration_error_um"), "route": mm.get("route"),
               "states": pd.Series([w["state"] for w in wm]).value_counts().to_dict(),
               "reasons": {k[:90]: int(v) for k, v in pd.Series([w["reason"] for w in wm if w["reason"]]).value_counts().items()}}
        (out / f"measure_{name}.json").write_text(json.dumps(res, indent=1, default=str))
        print(name, json.dumps(res, default=str)[:900])


if __name__ == "__main__":
    main()
