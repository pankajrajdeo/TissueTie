import json, os, shutil, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "common"))
import numpy as np
import adapt

a, inp = adapt.args()
hd = inp.get("hd")
planted = inp.get("planted", "none")
section = inp["id"]
proj = a.out + "/project"
if hd:
    if planted != "none":
        adapt.not_applicable(a.out, "planted transforms are not part of the Visium HD comparison")
        raise SystemExit(0)
    import pandas as pd
    mpp, bin_um = float(hd["microns_per_pixel"]), float(hd["bin_um"])
    src = f"{hd['binned']}/square_008um/spatial"
    stage = a.out + "/hd_in"
    shutil.rmtree(stage, ignore_errors=True)
    sdir = stage + "/binned_outputs/square_008um/spatial"
    os.makedirs(sdir)
    df = pd.read_parquet(src + "/tissue_positions.parquet")
    df["pxl_col_in_fullres"] = (df["array_col"].to_numpy(float) + 0.5) * bin_um / mpp
    df["pxl_row_in_fullres"] = (df["array_row"].to_numpy(float) + 0.5) * bin_um / mpp
    df.to_parquet(sdir + "/tissue_positions.parquet")
    shutil.copy(src + "/scalefactors_json.json", sdir + "/scalefactors_json.json")
    he_um = xe_um = mpp
    shutil.rmtree(proj, ignore_errors=True)
    cmd = [os.path.join(os.path.dirname(sys.executable), "tissuetie"), "--threads", "8", "align", stage, "--image", hd["he_btf"], "--um-per-px", str(mpp), "--bin-size", str(int(bin_um)), "--out", proj, "--section", section, "--no-overlay"]
    how = "tissuetie align on the Visium HD 8 um bin positions placed in the array-grid frame (the vendor's pxl positions are not given) and the full-resolution H&E"
    if inp.get("mol_kind") == "bin_counts":
        cmd += ["--reference", inp["mol"], "--reference-um-per-px", str(inp["mol_px_um"][0]), "--reference-kind", "fluorescence"]
        how += "; reference = total counts per 8 um bin as an image in the layer frame (TissueTie does not read the count matrix itself)"
else:
    nat = inp.get("native")
    planted = inp.get("planted", "none")
    if not nat or (planted != "none" and inp.get("start") == "B"):
        adapt.not_applicable(a.out, "TissueTie takes the Xenium bundle and the H&E; the planted transform under start B is on the H&E canvas, not a bundle a user has")
        raise SystemExit(0)
    stage = a.out + "/bundle"
    shutil.rmtree(stage, ignore_errors=True)
    os.makedirs(stage + "/morphology_focus")
    he_um, xe_um = float(nat["he_native_um_per_px"]), float(nat["dapi_native_um_per_px"])
    if planted == "none":
        for f, dst in (("nucleus_boundaries.parquet", "nucleus_boundaries.parquet"), ("cells.parquet", "cells.parquet"), ("experiment.xenium", "experiment.xenium"), ("morphology_focus_0000.ome.tif", "morphology_focus/morphology_focus_0000.ome.tif")):
            os.symlink(nat["dapi_native"] if f.startswith("morphology_focus") else f"{nat['xenium_dir']}/{f}", f"{stage}/{dst}")
    else:
        import pandas as pd, tifffile
        import geom as G
        ext = inp["orig_layer_extent_um"]
        chain = G.Chain(None, G.Planted(planted, ext, seed=0), ext)
        cells = pd.read_parquet(f"{nat['xenium_dir']}/cells.parquet")
        xy = cells[["x_centroid", "y_centroid"]].to_numpy(float)
        fwd, keep = chain.forward(xy), chain.keep(xy)
        cells["x_centroid"], cells["y_centroid"] = fwd[:, 0], fwd[:, 1]
        cells = cells[keep]
        cells.to_parquet(f"{stage}/cells.parquet")
        nb = pd.read_parquet(f"{nat['xenium_dir']}/nucleus_boundaries.parquet")
        nb = nb[nb["cell_id"].isin(set(cells["cell_id"]))].copy()
        v = chain.forward(nb[["vertex_x", "vertex_y"]].to_numpy(float))
        nb["vertex_x"], nb["vertex_y"] = v[:, 0], v[:, 1]
        nb.to_parquet(f"{stage}/nucleus_boundaries.parquet")
        os.symlink(f"{nat['xenium_dir']}/experiment.xenium", f"{stage}/experiment.xenium")
        mol = tifffile.imread(inp["mol"])
        wm = float(inp["mol_px_um"][0])
        tifffile.imwrite(f"{stage}/morphology_focus/morphology_focus_0000.ome.tif", mol.astype(np.uint16), ome=True, metadata={"axes": "YX", "PhysicalSizeX": wm, "PhysicalSizeY": wm, "PhysicalSizeXUnit": "um", "PhysicalSizeYUnit": "um"}, tile=(512, 512), compression="zlib")
        xe_um = wm
    section = inp["id"]
    proj = a.out + "/project"
    shutil.rmtree(proj, ignore_errors=True)
    he_path, he_copy, plant_s = nat["he_native"], None, 0.0
    if inp.get("planted_he"):
        import time
        he_copy = a.out + "/he_planted.ome.tif"
        t0 = time.time()
        pr = subprocess.run([os.path.join(os.path.dirname(os.path.dirname(sys.executable)), "..", "cmp_seg", "bin", "python"), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "common", "plant_he.py"), "--src", nat["he_native"], "--dst", he_copy, "--planted", inp["planted_he"], "--extent_um", str(inp["image_extent_um"][0]), str(inp["image_extent_um"][1]), "--he_um", str(he_um)], capture_output=True, text=True)
        if pr.returncode != 0:
            if os.path.exists(he_copy):
                os.remove(he_copy)
            raise SystemExit("could not write the transformed H&E copy: " + (pr.stderr.strip().splitlines() or ["plant_he failed"])[-1])
        he_path = he_copy
        plant_s = time.time() - t0
    cmd = [os.path.join(os.path.dirname(sys.executable), "tissuetie"), "--threads", "8", "align", stage, "--image", he_path, "--um-per-px", str(he_um), "--out", proj, "--section", section,
           "--reference", stage + "/morphology_focus/morphology_focus_0000.ome.tif", "--reference-um-per-px", str(xe_um), "--no-overlay"]
    how = "tissuetie align on the Xenium bundle and the native H&E, reference = morphology image"
    if inp.get("planted_he"):
        how += f"; H&E copy transformed ({inp['planted_he']}) in {plant_s:.0f} s (recorded as prep_s and taken out of wall_s), pixel size kept, copy deleted after the run"
if inp.get("start") == "B":
    X0 = np.asarray(inp["base_um"], float)
    Hx2h = np.diag([1 / he_um, 1 / he_um, 1.0]) @ X0 @ np.diag([xe_um, xe_um, 1.0])
    G = np.linalg.inv(Hx2h)
    with open(a.out + "/start_matrix.csv", "w", newline="") as f:
        f.write("\r\n".join(",".join(repr(float(v)) for v in row) for row in G))
    cmd += ["--alignment", a.out + "/start_matrix.csv"]
    how += "; start = Explorer matrix of the pre-oriented frame"
try:
    r = subprocess.run(cmd, capture_output=True, text=True)
finally:
    if not hd and he_copy and os.path.exists(he_copy):
        os.remove(he_copy)
open(a.out + "/tissuetie.log", "w").write(r.stdout[-6000:] + "\n" + r.stderr[-4000:])
folder = f"{proj}/sections/{section}/layer"
if r.returncode != 0 or not os.path.exists(folder + "/transform.json"):
    raise SystemExit((r.stderr.strip().splitlines() or r.stdout.strip().splitlines() or ["tissuetie align failed"])[-1][:300])
from tissuetie.project import record_from_doc
from tissuetie.transforms import apply_transform
doc = json.load(open(folder + "/transform.json"))
layer, pts_all = np.load(a.out + "/layer_raw.npy"), np.load(a.out + "/points.npy")
if planted != "none" or len(pts_all) > len(layer):
    layer = pts_all
mapped = np.asarray(apply_transform(record_from_doc(doc), layer), float)
np.save(a.out + "/mapped.npy", mapped)
verdict = (r.stdout.strip().splitlines() or [""])[0]
shutil.rmtree(stage, ignore_errors=True)
FINAL = f"<work>/comparators/wheel_{a.setting[1:]}/FROZEN.txt"
FROZEN = open(FINAL).read().strip().replace("\n", " ") if os.path.exists(FINAL) else None
COMMIT = {"cec8efb8": "ec8efb8 development wheel (installed as tt_pkg_ec8efb8, not frozen; its SHA-256 is not recorded here)", "c7f2df43": "7f2df43 (wheel SHA-256 615f15be...)", "c76f41ae": "76f41ae intermediate (wheel SHA-256 43367f11...)", "c3f91bec": "3f91bec intermediate (wheel SHA-256 dcdf4f85...)", "c34e9d4b": "34e9d4b intermediate (wheel SHA-256 ccbeae93...)"}.get(a.setting, "50f744c (wheel SHA-256 8f1164a5...)")
COMMIT = FROZEN or COMMIT
adapt.done(a.out, nonrigid=bool(doc.get("warp")), notes=f"TissueTie {COMMIT} {how}; verdict: {verdict[:200]}; tier {doc.get('tier')}", tier=doc.get("tier"), prep_s=round(plant_s, 1) if not hd else 0.0)
