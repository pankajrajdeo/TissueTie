import json, os, os, shutil, sys
from pathlib import Path
import numpy as np
import cv2
import tifffile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "lung"))
import run_section as R
import imgio
import render

OUT = Path("<work>/comparators/work/set2")
SCR = Path("<work>/comparators/work/scratch2")
W_MIN = 2.0


def main(key):
    from tissuetie.inputs import read_molecular
    from tissuetie.workflow import image_pixel_size
    from tissuetie.propose import supplied, readers

    row = R.load_row(HERE.parent / "lung" / "sections.tsv", key)
    safe = f"{row['set']}__{row['section']}"
    scratch, out = SCR / safe, OUT / safe
    shutil.rmtree(scratch, ignore_errors=True)
    shutil.rmtree(out, ignore_errors=True)
    scratch.mkdir(parents=True)
    out.mkdir(parents=True)
    entries = json.loads(row["extract"])
    R.extract(entries, scratch, False, False)
    align_args, check_args = R.arguments(row, set(), False, "")
    filled = R.fill(check_args, scratch, out)
    mol_arg = filled[1]
    flags = {filled[i]: filled[i + 1] for i in range(2, len(filled) - 1) if filled[i].startswith("--")}
    kw = {}
    for flag, name, cast in (("--reference", "reference_image", str), ("--pairing", "pairing", str), ("--platform", "platform", str), ("--unit", "unit", str),
                             ("--reference-um-per-px", "reference_um_per_px", float), ("--reference-kind", "reference_kind", str), ("--scalefactors", "scalefactors_file", str),
                             ("--table", "table_name", str), ("--coordinate-um-per-px", "coordinate_um_per_px", float)):
        if flag in flags:
            kw[name] = cast(flags[flag])
    if "scalefactors_file" not in kw:
        import glob, gzip
        for g in sorted(glob.glob(str(scratch / "spatial" / "*scalefactors*json*"))):
            if g.endswith(".gz"):
                plain = g[:-3]
                if not os.path.exists(plain):
                    with gzip.open(g, "rb") as fi, open(plain, "wb") as fo:
                        shutil.copyfileobj(fi, fo)
                g = plain
            kw["scalefactors_file"] = g
            break
    declared = float(flags["--um-per-px"]) if "--um-per-px" in flags else None
    mol = read_molecular(mol_arg, **kw)
    he_um, _, _ = image_pixel_size(Path(row["image"]), declared)
    handmade = json.loads(Path(row["handmade_archive"]).read_text())
    L, t = R.handmade_um(row, handmade, mol, he_um)
    xy_s, _ = R.sample(mol.xy)
    hand = xy_s @ L.T + t
    sup = supplied.load(mol.files, he_um)
    ref = sup.reference
    if ref is not None:
        img = ref.image
        um = float(ref.um_per_px)
        kind = "brightfield" if ref.kind == "brightfield" else "fluorescence"
        source = "layer reference image " + ref.source
    else:
        um, kind, source, img = None, "density", "rendered density image of the layer positions", None
    w = max(W_MIN, um) if um else W_MIN
    if img is not None:
        if img.ndim == 3 and img.shape[2] > 3:
            img = img[..., :3]
        molimg, mol_eff = imgio.to_w(img, um, w)
        if molimg.dtype != np.uint8 and molimg.dtype != np.uint16:
            molimg = molimg.astype(np.float32)
        info = {}
    else:
        molimg, info = render.density_image(mol.xy, w)
        mol_eff = (w, w)
    he, hpx = imgio.read_level(row["image"], he_um, w)
    he, he_eff = imgio.to_w(he, hpx, w)
    if he.ndim == 3:
        he = he[..., :3]
    tifffile.imwrite(out / "he.tif", he, photometric="rgb" if he.ndim == 3 else "minisblack", compression="zlib", tile=(512, 512))
    tifffile.imwrite(out / "mol.tif", molimg, photometric="rgb" if molimg.ndim == 3 else "minisblack", compression="zlib", tile=(512, 512))
    np.savez(out / "points.npz", layer_um=xy_s, image_um=hand)
    vendor = None
    try:
        if mol.files.loupe is not None:
            lp = readers.read_loupe(mol.files.loupe)
            c = supplied._loupe(lp, readers.read_positions(mol.files.positions), readers.read_scalefactors(mol.files.scalefactors), he_um)
            A = np.c_[c.layer_um, np.ones(len(c.layer_um))]
            coef, *_ = np.linalg.lstsq(A, c.image_um, rcond=None)
            vendor = {"kind": "loupe_alignment_fitted_affine", "matrix_um": [list(coef[:2, 0]) + [coef[2, 0]], list(coef[:2, 1]) + [coef[2, 1]], [0, 0, 1]], "n_spots": int(len(A)), "file": Path(mol.files.loupe).name}
        elif mol.files.explorer_alignment is not None:
            G = readers.read_explorer_matrix(mol.files.explorer_alignment)
            G = np.vstack([G, [0, 0, 1]]) if G.shape == (2, 3) else G
            fixed_um = float(mol.files.reference_um_per_px or mol.fixed_um_per_px)
            native = float(row["px_um_native"])
            M = np.diag([native, native, 1.0]) @ np.linalg.inv(G) @ np.diag([1 / fixed_um, 1 / fixed_um, 1.0])
            vendor = {"kind": "explorer_matrix", "matrix_um": M.tolist(), "file": Path(mol.files.explorer_alignment).name, "he_native_um": native, "xenium_um": fixed_um}
        elif row["platform"] in ("visium", "visium_hd") and mol.layer_um_per_px:
            s = he_um / float(mol.layer_um_per_px)
            vendor = {"kind": "space_ranger_frame", "matrix_um": [[s, 0, 0], [0, s, 0], [0, 0, 1]], "note": "image pixel = full-resolution pixel of the Space Ranger frame"}
    except Exception as exc:
        vendor = {"kind": "error", "error": f"{type(exc).__name__}: {' '.join(str(exc).split())[:300]}"}
    doc = {"id": safe, "set": row["set"], "section": row["section"], "platform": row["platform"], "pairing": row["pairing"], "w_um": w, "he": str(out / "he.tif"), "mol": str(out / "mol.tif"),
           "mol_kind": kind, "mol_source": source, "he_shape_hw": list(he.shape[:2]), "mol_shape_hw": list(molimg.shape[:2]), "he_px_um": list(he_eff), "mol_px_um": list(mol_eff),
           "layer_extent_um": [molimg.shape[1] * mol_eff[0], molimg.shape[0] * mol_eff[1]], "image_extent_um": [he.shape[1] * he_eff[0], he.shape[0] * he_eff[1]],
           "reference": {"kind": "points_npz", "points_npz": str(out / "points.npz"), "n_points": int(len(xy_s)), "n_points_total": int(len(mol.xy)), "source": "hand-made transform, stage 2 sample (seed 0, up to 20000)"},
           "vendor": vendor, "render": info, "handmade_tier": row["handmade_tier"], "handmade_residual_um": row["handmade_residual_um"], "native": None}
    json.dump(doc, open(out / "inputs.json", "w"), indent=1, default=str)
    shutil.rmtree(scratch, ignore_errors=True)
    print(safe, kind, w, he.shape, molimg.shape, (vendor or {}).get("kind"))


if __name__ == "__main__":
    main(sys.argv[1])
