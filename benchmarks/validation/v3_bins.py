import argparse, glob, json, os
import numpy as np
import pandas as pd
import tifffile
from scipy.stats import rankdata
import v3_common as C

A = "<benchmark_archive>/sets"
BASE_BIN_UM = 8.0
GROUPS = (1, 2, 7)
SAMPLE_UM = 2.0
STRIP = 1024


def hematoxylin_map(path, mpp):
    import zarr
    k = max(1, int(round(C.TARGET_UM / mpp)))
    t = tifffile.TiffFile(path)
    arr = zarr.open(t.series[0].levels[0].aszarr(), mode="r")
    if isinstance(arr, zarr.Group):
        arr = arr["0"]
    h0, w0 = arr.shape[:2]
    h, w = h0 // k, w0 // k
    out = np.zeros((h, w), np.float32)
    for r0 in range(0, h, STRIP):
        r1 = min(r0 + STRIP, h)
        blk = np.asarray(arr[r0 * k:r1 * k, :w * k, :3]).astype(np.float32)
        rgb = blk.reshape(r1 - r0, k, w, k, 3).mean(axis=(1, 3))
        out[r0:r1] = C.hematoxylin_od(rgb)
    t.close()
    return out, k * mpp


def spearman(rank_a, b):
    rb = rankdata(b)
    ra = rank_a - rank_a.mean()
    rb = rb - rb.mean()
    return float((ra * rb).sum() / np.sqrt((ra * ra).sum() * (rb * rb).sum()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--section", required=True)
    a = ap.parse_args()
    sid = a.section
    d = f"{A}/{sid}"
    sp = f"{d}/binned_outputs/square_008um/spatial"
    mpp = float(json.load(open(f"{sp}/scalefactors_json.json"))["microns_per_pixel"])
    df = pd.read_parquet(f"{sp}/tissue_positions.parquet")
    m = df[df["in_tissue"] == 1]
    z = np.load(f"{C.CMP}/work/hdb/{sid}/bin_counts.npz")
    tot = pd.Series(z["total"], index=z["barcodes"]).reindex(m["barcode"].to_numpy()).fillna(0).to_numpy()
    ar, ac = m["array_row"].to_numpy(np.int64), m["array_col"].to_numpy(np.int64)
    layer = np.c_[(ac + 0.5) * BASE_BIN_UM, (ar + 0.5) * BASE_BIN_UM]
    image = np.c_[m["pxl_col_in_fullres"].to_numpy(float), m["pxl_row_in_fullres"].to_numpy(float)] * mpp
    X, *_ = np.linalg.lstsq(np.c_[layer, np.ones(len(layer))], image, rcond=None)
    lin = X[:2]
    resid = np.hypot(*(image - np.c_[layer, np.ones(len(layer))] @ X).T)

    he_path = glob.glob(f"{d}/*_tissue_image.btf")[0]
    hmap, ps = hematoxylin_map(he_path, mpp)
    print(sid, hmap.shape, ps, flush=True)
    dirs = C.directions(sid, 4)
    rows = []
    for g in GROUPS:
        bin_um = BASE_BIN_UM * g
        key = (ar // g) * 1_000_003 + (ac // g)
        uk, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
        sums = np.bincount(inv, weights=tot, minlength=len(uk))
        full = cnt == g * g
        gr, gc = uk // 1_000_003, uk % 1_000_003
        centre = np.c_[(gc + 0.5) * bin_um, (gr + 0.5) * bin_um][full]
        counts = sums[full]
        n = max(2, int(round(bin_um / SAMPLE_UM)))
        off = ((np.arange(n) + 0.5) / n - 0.5) * bin_um
        gx, gy = np.meshgrid(off, off)
        offs_img = np.c_[gx.ravel(), gy.ravel()] @ lin
        c_img = np.c_[centre, np.ones(len(centre))] @ X
        rank_counts = rankdata(counts)
        for dd in C.D_BINS:
            vals = []
            for u in (dirs if dd > 0 else dirs[:1]):
                hb = np.empty(len(c_img), np.float32)
                for s in range(0, len(c_img), 20000):
                    pts = c_img[s:s + 20000, None, :] + offs_img[None, :, :] + u * dd
                    hb[s:s + 20000] = C.bilinear(hmap, pts[..., 0] / ps - 0.5, pts[..., 1] / ps - 0.5).mean(axis=1)
                vals.append(spearman(rank_counts, hb))
            rows.append({"section": sid, "bin_um": bin_um, "d_um": dd, "spearman": float(np.mean(vals)), "n_bins": int(len(counts))})
        print(bin_um, len(counts), flush=True)
    os.makedirs(f"{C.V23}/out_bins", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{C.V23}/out_bins/{sid}_bins.tsv", sep="\t", index=False)
    json.dump({"section": sid, "microns_per_pixel": mpp, "he_um_per_px_used": ps, "layer_to_image_p99_residual_um": float(np.percentile(resid, 99)),
               "layer_to_image_linear": lin.tolist(), "groups_8um": list(GROUPS)}, open(f"{C.V23}/out_bins/{sid}_image.json", "w"))


if __name__ == "__main__":
    main()
