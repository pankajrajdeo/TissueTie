import os, shutil, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "common"))
import numpy as np
import adapt

a, inp = adapt.args()
nat = inp.get("native")
if not nat or "planted" in inp["mol"]:
    adapt.not_applicable(a.out, "histoalign takes the Xenium nucleus polygons and morphology image with the full-resolution H&E; " + ("a pre-oriented or planted version of those files is not a supported user input" if nat else "this layer has no nucleus polygons in the prepared inputs"))
    raise SystemExit(0)
stage = a.out + "/xenium_in"
shutil.rmtree(stage, ignore_errors=True)
os.makedirs(stage)
os.makedirs(stage + "/morphology_focus")
for f, dst in (("nucleus_boundaries.parquet", "nucleus_boundaries.parquet"), ("cells.parquet", "cells.parquet"), ("experiment.xenium", "experiment.xenium"), ("morphology_focus_0000.ome.tif", "morphology_focus/morphology_focus_0000.ome.tif")):
    src = nat["dapi_native"] if f.startswith("morphology_focus") else f"{nat['xenium_dir']}/{f}"
    if os.path.exists(src):
        os.symlink(src, f"{stage}/{dst}")
work = a.out + "/ha_out"
shutil.rmtree(work, ignore_errors=True)
he_path, plant_note, he_copy, plant_s = nat["he_native"], "", None, 0.0
if inp.get("planted_he"):
    import json, time
    he_copy = a.out + "/he_planted.ome.tif"
    t0 = time.time()
    pr = subprocess.run([os.path.join(os.path.dirname(os.path.dirname(sys.executable)), "..", "cmp_seg", "bin", "python"), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "common", "plant_he.py"), "--src", nat["he_native"], "--dst", he_copy, "--planted", inp["planted_he"], "--extent_um", str(inp["image_extent_um"][0]), str(inp["image_extent_um"][1]), "--he_um", str(nat["he_native_um_per_px"])], capture_output=True, text=True)
    if pr.returncode != 0:
        if os.path.exists(he_copy):
            os.remove(he_copy)
        raise SystemExit("could not write the transformed H&E copy: " + (pr.stderr.strip().splitlines() or ["plant_he failed"])[-1])
    he_path = he_copy
    plant_s = time.time() - t0
    plant_note = f"; H&E copy transformed ({inp['planted_he']}) in {plant_s:.0f} s (recorded as prep_s and taken out of wall_s), pixel size kept, copy deleted after the run"
cmd = [os.path.join(os.path.dirname(sys.executable), "histoalign"), "register", "--xenium", stage, "--he", he_path, "--he-mpp", str(nat["he_native_um_per_px"]), "--out", work, "--threads", "8"]
if a.setting == "no_refinement":
    cmd += ["--max-shift-um", "0.001"]
try:
    r = subprocess.run(cmd, capture_output=True, text=True)
finally:
    if he_copy and os.path.exists(he_copy):
        os.remove(he_copy)
open(a.out + "/histoalign.log", "w").write(r.stdout[-8000:] + "\n" + r.stderr[-4000:])
if r.returncode != 0:
    raise SystemExit((r.stderr.strip().splitlines() or ["histoalign failed"])[-1])
G = np.loadtxt(work + "/he_to_xenium_global_alignment.csv", delimiter=",")
G = np.vstack([G, [0, 0, 1]]) if G.shape == (2, 3) else G
he_um, mol_um = nat["he_native_um_per_px"], nat["dapi_native_um_per_px"]
M = np.diag([he_um, he_um, 1.0]) @ np.linalg.inv(G) @ np.diag([1 / mol_um, 1 / mol_um, 1.0])
shutil.rmtree(stage, ignore_errors=True)
if inp.get("planted_he"):
    for dp, dn, fn in os.walk(work):
        for f in fn:
            fp = os.path.join(dp, f)
            if os.path.getsize(fp) > 5_000_000:
                os.remove(fp)
adapt.done(a.out, matrix_um=M.tolist(), notes=f"histoalign register (global affine, {a.setting}); Xenium nucleus polygons plus full-resolution H&E at {he_um} um/px; the vendor alignment file was not given" + plant_note, prep_s=round(plant_s, 1))
