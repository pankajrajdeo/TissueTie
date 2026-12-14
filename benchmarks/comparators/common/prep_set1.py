import json, os, sys
import numpy as np
import cv2
import tifffile
import pandas as pd

A = "<benchmark_archive>/sets"
W = float(os.environ.get("W", "2.0"))
OUT = "<work>/comparators/work/set1" + ("" if W == 1.0 else f"_w{W:g}")
IDS = {"crc_P1": "Xenium_V1_Human_Colon_Cancer_P1_CRC_Add_on_FFPE", "crc_P2": "Xenium_V1_Human_Colon_Cancer_P2_CRC_Add_on_FFPE", "crc_P5": "Xenium_V1_Human_Colon_Cancer_P5_CRC_Add_on_FFPE"}


def read_level(path, base_um, w, channel=None):
    with tifffile.TiffFile(path) as t:
        levels = t.series[0].levels
        h0 = levels[0].shape[levels[0].axes.index("Y")]
        best, px = 0, base_um
        for k, lv in enumerate(levels):
            p = base_um * h0 / lv.shape[lv.axes.index("Y")]
            if p <= w * 1.0001:
                best, px = k, p
        lv = levels[best]
        a = lv.asarray()
        if channel is not None:
            a = a[channel]
    return a, px


def to_w(a, px, w):
    s = px / w
    H, Wd = a.shape[:2]
    nW, nH = int(round(Wd * s)), int(round(H * s))
    Wc, Hc = int(round(nW / s)), int(round(nH / s))
    Wc, Hc = min(Wc, Wd), min(Hc, H)
    out = cv2.resize(np.ascontiguousarray(a[:Hc, :Wc]), (nW, nH), interpolation=cv2.INTER_AREA)
    return out, (Wc * px / nW, Hc * px / nH)


def main(sid):
    d = f"{A}/{sid}"
    pre = IDS[sid]
    out = f"{OUT}/{sid}"
    os.makedirs(out, exist_ok=True)
    he, hpx = read_level(f"{d}/{pre}_he_image.ome.tif", 0.2737768, W)
    he, he_eff = to_w(he, hpx, W)
    dapi, dpx = read_level(f"{d}/morphology_focus_0000.ome.tif", 0.2125, W, channel=0)
    dapi, mol_eff = to_w(dapi, dpx, W)
    tifffile.imwrite(f"{out}/he.tif", he, photometric="rgb", compression="zlib", tile=(512, 512))
    tifffile.imwrite(f"{out}/mol.tif", dapi.astype(np.uint16), photometric="minisblack", compression="zlib", tile=(512, 512))
    lm = pd.read_csv(f"{d}/{pre}_he_imagealignment.csv")
    layer = lm[["fixedX", "fixedY"]].to_numpy(float) * 0.2125
    image = lm[["alignmentX", "alignmentY"]].to_numpy(float) * 0.2737768
    doc = {"id": sid, "set": "xenium_10x_landmarks", "w_um": W, "he": f"{out}/he.tif", "mol": f"{out}/mol.tif", "mol_kind": "dapi",
           "he_shape_hw": list(he.shape[:2]), "mol_shape_hw": list(dapi.shape[:2]), "he_px_um": list(he_eff), "mol_px_um": list(mol_eff),
           "layer_extent_um": [dapi.shape[1] * mol_eff[0], dapi.shape[0] * mol_eff[1]], "image_extent_um": [he.shape[1] * he_eff[0], he.shape[0] * he_eff[1]],
           "reference": {"kind": "landmarks", "layer_um": layer.tolist(), "image_um": image.tolist(), "source": "10x he_imagealignment.csv (fixedX,fixedY in Xenium DAPI px at 0.2125 um; alignmentX,alignmentY in H&E px at 0.2737768 um)"}}
    doc["native"] = {"xenium_dir": d, "prefix": pre, "he_native": f"{d}/{pre}_he_image.ome.tif", "he_native_um_per_px": 0.2737768, "dapi_native": f"{d}/morphology_focus_0000.ome.tif", "dapi_native_um_per_px": 0.2125}
    json.dump(doc, open(f"{out}/inputs.json", "w"), indent=1)
    print(sid, he.shape, dapi.shape, he_eff, mol_eff, len(layer))


if __name__ == "__main__":
    main(sys.argv[1])
