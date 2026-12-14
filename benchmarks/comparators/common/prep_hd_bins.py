import glob, json, os, sys
import numpy as np
import cv2
import tifffile
import pandas as pd

A = "<benchmark_archive>/sets"
W = float(os.environ.get("W", "4.0"))
BIN = 8.0
OUT = "<work>/comparators/work/hdb"


def main(sid):
    d = f"{A}/{sid}"
    sp = f"{d}/binned_outputs/square_008um/spatial"
    sf = json.load(open(f"{sp}/scalefactors_json.json"))
    mpp = float(sf["microns_per_pixel"])
    df = pd.read_parquet(f"{sp}/tissue_positions.parquet")
    m = df[df["in_tissue"] == 1]
    ac, ar = m["array_col"].to_numpy(int), m["array_row"].to_numpy(int)
    layer = np.c_[(ac + 0.5) * BIN, (ar + 0.5) * BIN]
    image = np.c_[m["pxl_col_in_fullres"].to_numpy(float), m["pxl_row_in_fullres"].to_numpy(float)] * mpp
    nx, ny = int(df["array_col"].max()) + 1, int(df["array_row"].max()) + 1
    k = int(round(BIN / W))
    out = f"{OUT}/{sid}"
    counts_f = f"{out}/bin_counts.npz"
    if os.path.exists(counts_f):
        z = np.load(counts_f)
        tot = pd.Series(z["total"], index=z["barcodes"]).reindex(m["barcode"].to_numpy()).fillna(0).to_numpy()
        top = np.percentile(tot[tot > 0], 99.5)
        small = np.zeros((ny, nx), np.uint8)
        small[ar, ac] = np.clip(np.log1p(tot) / np.log1p(top) * 255, 0, 255).astype(np.uint8)
        kind = "bin_counts"
        note = "the layer image is the total counts per in-tissue 8 um bin, log1p scaled to the 99.5th percentile, at 4 um per pixel"
    else:
        small = np.zeros((ny, nx), np.uint8)
        small[ar, ac] = 255
        kind = "bin_mask"
        note = "the layer image is the raster of in-tissue 8 um bins (255 in tissue, 0 outside) at 4 um per pixel because the expression matrices were not kept; no density image can be made"
    mask = np.kron(small, np.ones((k, k), np.uint8))
    he_path = glob.glob(f"{d}/*_tissue_image.btf")[0]
    he_full = tifffile.imread(he_path)
    H0, W0 = he_full.shape[:2]
    f = W / mpp
    he = cv2.resize(he_full, (int(round(W0 / f)), int(round(H0 / f))), interpolation=cv2.INTER_AREA)
    del he_full
    he_eff = (W0 * mpp / he.shape[1], H0 * mpp / he.shape[0])
    os.makedirs(out, exist_ok=True)
    rng = np.random.default_rng(0)
    sel = rng.choice(len(layer), min(20000, len(layer)), replace=False)
    np.savez(f"{out}/points.npz", layer_um=layer[sel], image_um=image[sel])
    tifffile.imwrite(f"{out}/he.tif", he, photometric="rgb", compression="zlib", tile=(512, 512))
    tifffile.imwrite(f"{out}/mol.tif", mask, photometric="minisblack", compression="zlib", tile=(512, 512))
    doc = {"id": sid, "set": "visium_hd_bins", "section": sid, "w_um": W, "he": f"{out}/he.tif", "mol": f"{out}/mol.tif", "mol_kind": kind,
           "he_shape_hw": list(he.shape[:2]), "mol_shape_hw": list(mask.shape), "he_px_um": list(he_eff), "mol_px_um": [W, W],
           "layer_extent_um": [mask.shape[1] * W, mask.shape[0] * W], "image_extent_um": [W0 * mpp, H0 * mpp],
           "reference": {"kind": "points_npz", "points_npz": f"{out}/points.npz", "n_points": int(len(sel)),
                         "source": "Space Ranger tissue_positions.parquet of the 8 um bins: pxl_*_in_fullres times microns_per_pixel is the vendor's placement in the full-resolution H&E; the layer frame is the array grid with the bin centre at (index + 0.5) x 8 um; a reference, not ground truth, and the pixel-centre convention of pxl_* is not stated (at most 0.14 um)",
                         "n_in_tissue_bins": int(len(m)), "microns_per_pixel": mpp},
           "vendor": None, "native": None,
           "hd": {"dir": d, "he_btf": he_path, "binned": f"{d}/binned_outputs", "bin_um": BIN, "microns_per_pixel": mpp, "array_shape": [ny, nx]},
           "layer_note": note}
    json.dump(doc, open(f"{out}/inputs.json", "w"), indent=1)
    print(sid, he.shape, mask.shape, he_eff, len(m))


if __name__ == "__main__":
    main(sys.argv[1])
