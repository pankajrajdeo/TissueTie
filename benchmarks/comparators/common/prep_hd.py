import glob, io, json, os, sys, tarfile
import numpy as np
import cv2
import tifffile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import imgio

A = "<benchmark_archive>/sets"
W = float(os.environ.get("W", "2.0"))
HE_UM = float(os.environ.get("HE_UM", "0.2125"))
OUT = "<work>/comparators/work/hd"


def gray_small(img, size=600):
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY) if img.ndim == 3 else img
    s = size / max(g.shape)
    return cv2.resize(g, (max(1, int(g.shape[1] * s)), max(1, int(g.shape[0] * s))), interpolation=cv2.INTER_AREA), s


def ncc(a, b):
    m = (a > 0) & (b > 0)
    if m.sum() < 100:
        return -1.0
    x, y = a[m].astype(float), b[m].astype(float)
    x, y = x - x.mean(), y - y.mean()
    return float((x * y).sum() / (np.sqrt((x * x).sum() * (y * y).sum()) + 1e-9))


def main(sid):
    d = f"{A}/{sid}"
    loupe = json.load(open(glob.glob(f"{d}/*_alignment_file.json")[0]))
    T = np.array(loupe["cytAssistInfo"]["transformImages"], float)
    tar = tarfile.open(glob.glob(f"{d}/*_spatial.tar.gz")[0])
    cyt = tifffile.imread(io.BytesIO(tar.extractfile("spatial/cytassist_image.tiff").read()))
    he_path = glob.glob(f"{d}/*_tissue_image.btf")[0]
    he_full = tifffile.imread(he_path)
    H0, W0 = he_full.shape[:2]
    scale_T = float(np.sqrt(abs(np.linalg.det(T[:2, :2]))))
    cyt_um = HE_UM / scale_T
    f = W / HE_UM
    he = cv2.resize(he_full, (int(round(W0 / f)), int(round(H0 / f))), interpolation=cv2.INTER_AREA)
    he_eff = (W0 * HE_UM / he.shape[1], H0 * HE_UM / he.shape[0])
    del he_full
    cs = cyt_um / W
    cyt_w = cv2.resize(cyt, (int(round(cyt.shape[1] * cs)), int(round(cyt.shape[0] * cs))), interpolation=cv2.INTER_LINEAR)
    mol_eff = (cyt.shape[1] * cyt_um / cyt_w.shape[1], cyt.shape[0] * cyt_um / cyt_w.shape[0])
    cg, sc = gray_small(cyt)
    hg, sh = gray_small(he)
    Th = np.linalg.inv(T)
    S_c = np.diag([sc, sc, 1.0])
    def warp_he_into_cyt(Mhe2cyt):
        full_he_to_small_he = np.diag([1 / f * sh, 1 / f * sh, 1.0])
        G = S_c @ Mhe2cyt @ np.linalg.inv(full_he_to_small_he)
        return cv2.warpAffine(hg, G[:2], (cg.shape[1], cg.shape[0]), flags=cv2.INTER_AREA, borderValue=0)
    ca, cb = warp_he_into_cyt(T), warp_he_into_cyt(Th)
    audit = {"he_px_to_cyt_px_ncc": ncc(255 - cg, 255 - ca), "cyt_px_to_he_px_ncc": ncc(255 - cg, 255 - cb)}
    he_to_cyt = T if audit["he_px_to_cyt_px_ncc"] >= audit["cyt_px_to_he_px_ncc"] else Th
    audit["direction_used"] = "he_px_to_cyt_px" if he_to_cyt is T else "cyt_px_to_he_px"
    cyt_to_he = np.linalg.inv(he_to_cyt)
    g = cv2.cvtColor(cyt, cv2.COLOR_RGB2GRAY)
    _, tm = cv2.threshold(cv2.GaussianBlur(g, (0, 0), 6), 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ys, xs = np.nonzero(tm)
    rng = np.random.default_rng(0)
    k = rng.choice(len(xs), min(20000, len(xs)), replace=False)
    pts_cyt = np.c_[xs[k] + 0.5, ys[k] + 0.5]
    pts_he = (cyt_to_he @ np.c_[pts_cyt, np.ones(len(pts_cyt))].T).T[:, :2]
    out = f"{OUT}/{sid}"
    os.makedirs(out, exist_ok=True)
    np.savez(f"{out}/points.npz", layer_um=pts_cyt * cyt_um, image_um=pts_he * HE_UM)
    tifffile.imwrite(f"{out}/he.tif", he, photometric="rgb", compression="zlib", tile=(512, 512))
    tifffile.imwrite(f"{out}/mol.tif", cyt_w, photometric="rgb", compression="zlib", tile=(512, 512))
    doc = {"id": sid, "set": "visium_hd_image_only", "section": sid, "w_um": W, "he": f"{out}/he.tif", "mol": f"{out}/mol.tif", "mol_kind": "brightfield",
           "he_shape_hw": list(he.shape[:2]), "mol_shape_hw": list(cyt_w.shape[:2]), "he_px_um": list(he_eff), "mol_px_um": list(mol_eff),
           "layer_extent_um": [cyt_w.shape[1] * mol_eff[0], cyt_w.shape[0] * mol_eff[1]], "image_extent_um": [he.shape[1] * he_eff[0], he.shape[0] * he_eff[1]],
           "reference": {"kind": "points_npz", "points_npz": f"{out}/points.npz", "n_points": int(len(pts_cyt)),
                         "source": "Loupe alignment JSON cytAssistInfo.transformImages (CytAssist image to full-resolution H&E), direction chosen by correlation audit; a reference, not ground truth",
                         "assumed_he_um_per_px": HE_UM, "audit": audit, "cytassist_um_per_px": cyt_um},
           "vendor": None, "native": None,
           "blocked_native": "the bins are not fetched: no tissue positions and no scale factors, so the tool that reads a molecular layer has no layer; only the CytAssist image and the full-resolution H&E are on disk"}
    json.dump(doc, open(f"{out}/inputs.json", "w"), indent=1)
    print(sid, he.shape, cyt_w.shape, audit, cyt_um)


if __name__ == "__main__":
    main(sys.argv[1])
