"""Variants of the H&E nucleus detector against the Xenium nucleus centroids on the report windows of the development pair
crc_P1, by layer-density tercile: recall and precision within 3 um and the median centroid error of the matched pairs.
Only crc_P1 is used."""
import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from crc_b1_table import centroid_error  # noqa: E402
from crc_detector import D, HE_UM, PRE, UM, XE_UM, scores, similarity  # noqa: E402


def optical_density(img, s):
    table = -np.log10(np.maximum(np.arange(256, dtype=np.float32), 1.0) / 255.0)
    return table[img[..., 0]] - s.green_weight * table[img[..., 1]]


def blur(a, sigma):
    return cv2.GaussianBlur(a, (2 * int(4.0 * sigma + 0.5) + 1,) * 2, sigma, borderType=cv2.BORDER_REFLECT)


def mad(a):
    return 1.4826 * float(np.median(np.abs(a - np.median(a))))


def detect(img, s, *, sigmas=None, z=None, separation=None, noise_cap=None, background=None, mode="dog"):
    from tissuetie.propose.nucleus_density import PADDING

    h = optical_density(img, s)
    pad = img.max(axis=-1) <= PADDING
    h[pad] = 0
    sig = sigmas or (1.5,)
    bg = background or 10.0
    if mode == "ss":
        from scipy import spatial

        caps = noise_cap if noise_cap is not None else [None] * len(sig)
        stack = []
        for g, c in zip(sig, caps):
            r = -(g / UM) ** 2 * cv2.Laplacian(blur(h, g / UM), cv2.CV_32F, ksize=1)
            n = mad(r) if c is None else min(mad(r), c)
            stack.append(r / n)
        stack = np.stack(stack)
        sep = separation or s.separation_um
        size = 2 * int(round(sep / UM)) + 1
        reach = max(1, int(round(s.glass_margin_um / UM)))
        yy, xx = np.mgrid[-reach:reach + 1, -reach:reach + 1]
        diamond = (np.abs(yy) + np.abs(xx) <= reach).astype(np.uint8)
        glass = cv2.dilate((img.min(axis=-1) > s.glass_level).astype(np.uint8), diamond).astype(bool)
        pts, zs = [], []
        for k in range(len(sig)):
            ok = stack[k] == cv2.dilate(stack[k], np.ones((size, size), np.uint8))
            if k > 0:
                ok &= stack[k] >= stack[k - 1]
            if k < len(sig) - 1:
                ok &= stack[k] >= stack[k + 1]
            ok &= (stack[k] > (z or 2.0)) & ~glass & ~pad
            y, x = np.nonzero(ok)
            pts.append(np.c_[x + 0.5, y + 0.5]), zs.append(stack[k][y, x])
        pts, zs = np.vstack(pts), np.concatenate(zs)
        if len(pts) > 1:
            order = np.argsort(-zs)
            tree = spatial.cKDTree(pts * UM)
            keep = np.ones(len(pts), bool)
            for i in order:
                if keep[i]:
                    for j in tree.query_ball_point(pts[i] * UM, sep):
                        if j != i and zs[j] <= zs[i]:
                            keep[j] = False
            pts = pts[keep]
        return pts * UM, 1.0
    if mode == "logz":
        caps = noise_cap if noise_cap is not None else [None] * len(sig)
        best, noise = None, 0.0
        for g, c in zip(sig, caps):
            r = -(g / UM) ** 2 * cv2.Laplacian(blur(h, g / UM), cv2.CV_32F, ksize=1)
            n = mad(r) if c is None else min(mad(r), c)
            best = r / n if best is None else np.maximum(best, r / n)
            noise += n
        dog, noise_cap, noise = best, None, 1.0
    elif mode == "dog":
        dog = np.max([blur(h, g / UM) - blur(h, bg / UM) for g in sig], axis=0) if len(sig) > 1 else blur(h, sig[0] / UM) - blur(h, bg / UM)
    else:
        dog = np.max([(g / UM) ** 2 * cv2.Laplacian(blur(h, g / UM), cv2.CV_32F, ksize=1) * -1 for g in sig], axis=0)
    noise = noise if mode == "logz" else mad(dog)
    if noise_cap is not None:
        noise = min(noise, noise_cap)
    sep = separation or s.separation_um
    size = 2 * int(round(sep / UM)) + 1
    reach = max(1, int(round(s.glass_margin_um / UM)))
    yy, xx = np.mgrid[-reach:reach + 1, -reach:reach + 1]
    diamond = (np.abs(yy) + np.abs(xx) <= reach).astype(np.uint8)
    glass = cv2.dilate((img.min(axis=-1) > s.glass_level).astype(np.uint8), diamond).astype(bool)
    peak = (dog == cv2.dilate(dog, np.ones((size, size), np.uint8))) & (dog > (z or s.contrast_z) * noise) & ~glass & ~pad
    y, x = np.nonzero(peak)
    return np.c_[x + 0.5, y + 0.5] * UM, noise


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--grid", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    from tissuetie import align
    from tissuetie.propose import nucleus_density as nd
    from tissuetie.pyramid import open_pyramid
    from tissuetie.stain import FeatureSettings
    from tissuetie.tissue import POROUS, find_tissue
    from tissuetie.transforms import apply_transform

    s = FeatureSettings()
    lm = pd.read_csv(D / f"{PRE}_he_imagealignment.csv")
    m = similarity(lm[["fixedX", "fixedY"]].to_numpy(float) * XE_UM, lm[["alignmentX", "alignmentY"]].to_numpy(float) * HE_UM)
    nb = pd.read_parquet(D / "nucleus_boundaries.parquet")
    nimg = apply_transform({"matrix": m.tolist()}, nb.groupby("cell_id")[["vertex_x", "vertex_y"]].mean().to_numpy(float))
    variants = {
        "current": {},
        "z1.5": {"z": 1.5}, "z1.0": {"z": 1.0}, "z0.5": {"z": 0.5},
        "sep2.0": {"separation": 2.0}, "sep3.5": {"separation": 3.5},
        "sigma1.0": {"sigmas": (1.0,)}, "sigma2.0": {"sigmas": (2.0,)}, "sigma2.5": {"sigmas": (2.5,)},
        "bg6": {"background": 6.0}, "bg15": {"background": 15.0},
        "ms": {"sigmas": (1.5, 2.5, 3.5)}, "ms_bg6": {"sigmas": (1.5, 2.5, 3.5), "background": 6.0},
        "log": {"sigmas": (1.5, 2.5, 3.5), "mode": "log"},
    }
    cap_variants = {"floor": {}, "floor_ms": {"sigmas": (1.5, 2.5, 3.5)}, "floor_z1.5": {"z": 1.5}, "floor_ms_z1.5": {"sigmas": (1.5, 2.5, 3.5), "z": 1.5}}
    if a.grid:
        variants = {"dog_current": {}, "log": {"sigmas": (1.5, 2.5, 3.5), "mode": "log"}}
        cap_variants = {}
        for mode in ("ss",):
            for sig in ((1.5, 2.5, 3.5), (1.5, 2.5), (1.0, 1.5, 2.0, 3.0)):
                for cap in (1.0, 1.5):
                    for z in (2.0, 3.0, 4.0, 5.0):
                        cap_variants[f"{mode}_{'-'.join(map(str, sig))}_cap{cap}_z{z}"] = {"sigmas": sig, "mode": mode, "z": z, "cap": cap}
    rows = []
    with open_pyramid(D / f"{PRE}_he_image.ome.tif") as pyr:
        tissue = find_tissue(pyr, POROUS)
        windows = align.tissue_windows(tissue, nd.REPORT)
        have = {(int(p[0]), int(p[1])) for p in np.floor(nimg / nd.WINDOW_UM).astype(int)}
        windows = [w for w in windows if (int(round(w[0] / nd.WINDOW_UM)), int(round(w[1] / nd.WINDOW_UM))) in have]
        imgs = []
        for x0, y0 in windows:
            ln = nimg[(nimg[:, 0] >= x0) & (nimg[:, 0] < x0 + nd.WINDOW_UM) & (nimg[:, 1] >= y0) & (nimg[:, 1] < y0 + nd.WINDOW_UM)]
            if len(ln) < 20:
                continue
            img = np.asarray(pyr.read_um(x0, y0, nd.WINDOW_UM, nd.WINDOW_UM, int(nd.WINDOW_UM / UM), int(nd.WINDOW_UM / UM))[..., :3],
                             dtype=np.uint8)
            imgs.append((x0, y0, ln, img))
        rng = np.random.default_rng(0)
        lattice = [imgs[i] for i in rng.choice(len(imgs), size=min(64, len(imgs)), replace=False)]
        floors = {}

        def floor_of(kw):
            key = (kw.get("mode", "dog"), tuple(kw.get("sigmas") or ()))
            if key not in floors:
                floors[key] = float(np.quantile([detect(img, s, sigmas=kw.get("sigmas"), mode=kw.get("mode", "dog"))[1] for *_, img in lattice], 0.25))
            return floors[key]

        floor = floor_of({})
        for x0, y0, ln, img in imgs:
            base = {"layer": len(ln)}
            for name, kw in variants.items():
                found, noise = detect(img, s, **kw)
                found = found + [x0, y0]
                rec, prec = scores(found, ln)
                rows.append({**base, "variant": name, "detected": len(found), "recall": rec, "precision": prec,
                             "centroid_um": centroid_error(found, ln), "noise": noise})
            for name, kw in cap_variants.items():
                kw = dict(kw)
                cap = kw.pop("cap", 1.5)
                if kw.get("mode") in ("logz", "ss"):
                    caps = [cap * floor_of({"mode": "log", "sigmas": (g,)}) for g in kw["sigmas"]]
                    found, noise = detect(img, s, noise_cap=caps, **kw)
                else:
                    found, noise = detect(img, s, noise_cap=cap * floor_of(kw), **kw)
                found = found + [x0, y0]
                rec, prec = scores(found, ln)
                rows.append({**base, "variant": name, "detected": len(found), "recall": rec, "precision": prec,
                             "centroid_um": centroid_error(found, ln), "noise": noise})
    f = pd.DataFrame(rows)
    f["tercile"] = pd.qcut(f.layer, 3, labels=["low", "middle", "top"])
    f.to_csv(out / "detector_variants_detail.tsv", sep="\t", index=False)
    table = f.groupby(["variant", "tercile"], observed=True).agg(
        windows=("layer", "size"), detected_per_layer=("detected", lambda c: 0), recall=("recall", "median"), precision=("precision", "median"),
        centroid_um=("centroid_um", "median"), noise=("noise", "median")).reset_index()
    per = f.assign(dpl=f.detected / f.layer.clip(lower=1)).groupby(["variant", "tercile"], observed=True).dpl.median().reset_index()
    table["detected_per_layer"] = per.dpl.values
    table = table.round(3)
    table.to_csv(out / "detector_variants.tsv", sep="\t", index=False)
    (out / "floor.json").write_text(json.dumps({"floor": floor, "mads_q25": floor, "n_lattice": len(lattice)}))
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
