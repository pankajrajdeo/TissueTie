import os, shutil, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "common"))
import numpy as np
import tifffile
import adapt

a, inp = adapt.args()
if adapt.needs_fluorescence(inp, a.out, 'histology_align'):
    raise SystemExit(0)
import histology_align as ha

nat = inp.get("native")
if a.setting in ("default", "recommended", "memfit"):
    if not nat or "planted" in inp["mol"]:
        adapt.not_applicable(a.out, "the documented input is the run's own DAPI image and the full-resolution H&E; a pre-oriented or planted version of the native DAPI image is not a supported user input (use the common-file setting)")
        raise SystemExit(0)
    fixed, fpx = nat["dapi_native"], float(nat["dapi_native_um_per_px"])
    moving, mpx = nat["he_native"], float(nat["he_native_um_per_px"])
    signal = "auto" if a.setting == "recommended" else "dapi"
    stage = None
    ref_um = (fpx, mpx)
else:
    mol, he = adapt.load(inp)
    wm, wh = inp["mol_px_um"], inp["he_px_um"]
    stage = a.out + "/ha_in"
    shutil.rmtree(stage, ignore_errors=True)
    os.makedirs(stage)
    tifffile.imwrite(stage + "/dapi.ome.tif", mol.astype(np.uint16), ome=True, metadata={"axes": "YX", "PhysicalSizeX": wm[0], "PhysicalSizeY": wm[1], "PhysicalSizeXUnit": "µm", "PhysicalSizeYUnit": "µm"}, tile=(512, 512), compression="zlib")
    tifffile.imwrite(stage + "/he.ome.tif", he, ome=True, photometric="rgb", metadata={"axes": "YXS", "PhysicalSizeX": wh[0], "PhysicalSizeY": wh[1], "PhysicalSizeXUnit": "µm", "PhysicalSizeYUnit": "µm"}, tile=(512, 512), compression="zlib")
    fixed, fpx, moving, mpx = stage + "/dapi.ome.tif", float(wm[0]), stage + "/he.ome.tif", float(wh[0])
    signal = "dapi"
    ref_um = None
params = None
if a.setting in ("memfit", "commonfit"):
    params = ha.AlignParams(tile_um=2.0, tile_size_px=64)
res = ha.align_image(fixed, fpx, moving, signal=signal, moving_px_um=mpx, params=params)
M = np.asarray(res["M_mov2fix_px"], float)
Mi = np.linalg.inv(M)
qc = res.get("qc", {})
if stage:
    shutil.rmtree(stage, ignore_errors=True)
note = f"histology_align align_image(signal={signal!r}, params={'AlignParams(tile_um=2.0, tile_size_px=64): the documented tunables tile_um and tile_size_px set so the tile stage reads the 2 um images and fits 32 GB' if params else 'defaults'}), fixed=DAPI image at {fpx} um/px, moving=H&E at {mpx} um/px, M_mov2fix_px inverted; its own QC grade {qc.get('status')}: {qc.get('reasons')}"
if ref_um:
    D = np.diag([mpx, mpx, 1.0]) @ Mi @ np.diag([1 / fpx, 1 / fpx, 1.0])
    adapt.done(a.out, matrix_um=D.tolist(), notes=note)
else:
    adapt.done(a.out, matrix_px=Mi.tolist(), notes=note)
