import glob, json, os, sys
import numpy as np
import tifffile
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import imgio

A = "<benchmark_archive>/sets"
W = float(os.environ.get("W", "2.0"))
OUT = "<work>/comparators/work/xen"
DAPI = ("morphology_focus_0000.ome.tif", "morphology_focus.ome.tif", "ch0000_dapi.ome.tif")


def ome_px(path, default):
    with tifffile.TiffFile(path) as t:
        try:
            meta = tifffile.xml2dict(t.ome_metadata)["OME"]["Image"]
            meta = meta[0] if isinstance(meta, list) else meta
            return float(meta["Pixels"]["PhysicalSizeX"])
        except Exception:
            return default


def read_dapi(path, base_um):
    with tifffile.TiffFile(path) as t:
        axes = t.series[0].levels[0].axes
    return imgio.read_level(path, base_um, W, channel=0 if "C" in axes else None)


def main(sid):
    d = f"{A}/{sid}"
    he_path = glob.glob(f"{d}/*_he_image.ome.tif")[0]
    csv_path = glob.glob(f"{d}/*_he_imagealignment.csv")[0]
    dapi_path = next(f"{d}/{n}" for n in DAPI if os.path.exists(f"{d}/{n}"))
    exp = json.load(open(f"{d}/experiment.xenium"))
    xen_um = float(exp.get("pixel_size", 0.2125))
    he_um = ome_px(he_path, 0.2737768)
    out = f"{OUT}/{sid}"
    os.makedirs(out, exist_ok=True)
    he, hpx = imgio.read_level(he_path, he_um, W)
    he, he_eff = imgio.to_w(he, hpx, W)
    if he.ndim == 3:
        he = he[..., :3]
    dapi, dpx = read_dapi(dapi_path, xen_um)
    dapi, mol_eff = imgio.to_w(dapi, dpx, W)
    tifffile.imwrite(f"{out}/he.tif", he, photometric="rgb" if he.ndim == 3 else "minisblack", compression="zlib", tile=(512, 512))
    tifffile.imwrite(f"{out}/mol.tif", dapi.astype(np.uint16), photometric="minisblack", compression="zlib", tile=(512, 512))
    G = np.loadtxt(csv_path, delimiter=",")
    G = np.vstack([G, [0, 0, 1]]) if G.shape == (2, 3) else G
    cells = pd.read_parquet(f"{d}/cells.parquet", columns=["x_centroid", "y_centroid"])
    xy = cells[["x_centroid", "y_centroid"]].to_numpy(float)
    rng = np.random.default_rng(0)
    idx = np.sort(rng.choice(len(xy), min(20000, len(xy)), replace=False))
    layer = xy[idx]
    px = np.c_[layer / xen_um, np.ones(len(layer))]
    he_px = (np.linalg.inv(G) @ px.T).T[:, :2]
    image = he_px * he_um
    np.savez(f"{out}/points.npz", layer_um=layer, image_um=image)
    doc = {"id": sid, "set": "xenium_vendor_matrix", "section": sid, "w_um": W, "he": f"{out}/he.tif", "mol": f"{out}/mol.tif", "mol_kind": "dapi",
           "he_shape_hw": list(he.shape[:2]), "mol_shape_hw": list(dapi.shape[:2]), "he_px_um": list(he_eff), "mol_px_um": list(mol_eff),
           "layer_extent_um": [dapi.shape[1] * mol_eff[0], dapi.shape[0] * mol_eff[1]], "image_extent_um": [he.shape[1] * he_eff[0], he.shape[0] * he_eff[1]],
           "reference": {"kind": "points_npz", "points_npz": f"{out}/points.npz", "n_points": int(len(layer)), "n_points_total": int(len(xy)),
                         "source": "10x Explorer alignment matrix as shipped (H&E px to Xenium px), applied to cell centroids; a reference, not ground truth"},
           "vendor": None, "native": {"xenium_dir": d, "he_native": he_path, "he_native_um_per_px": he_um, "dapi_native": dapi_path, "dapi_native_um_per_px": xen_um}}
    json.dump(doc, open(f"{out}/inputs.json", "w"), indent=1)
    print(sid, he.shape, dapi.shape, he_eff, mol_eff, len(layer), "det", float(np.linalg.det(G[:2, :2])))


if __name__ == "__main__":
    main(sys.argv[1])
