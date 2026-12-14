import os, sys, shutil
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "common"))
import numpy as np
import adapt

a, inp = adapt.args()
from valis import registration, micro_rigid_registrar

registration.init_jvm()
wm, wh = inp["mol_px_um"], inp["he_px_um"]
src, dst = a.out + "/valis_src", a.out + "/valis_out"
shutil.rmtree(src, ignore_errors=True)
shutil.rmtree(dst, ignore_errors=True)
os.makedirs(src)
os.symlink(inp["mol"], src + "/mol.tif")
os.symlink(inp["he"], src + "/he.tif")
kw = dict(reference_img_f="he.tif", align_to_reference=True)
if a.setting == "recommended":
    kw.update(micro_rigid_registrar_cls=micro_rigid_registrar.MicroRigidRegistrar, check_for_reflections=True)
reg = registration.Valis(src, dst, **kw)
reg.register()
slide = reg.get_slide("mol")
pts = np.load(a.points)
idx = (pts - 0.5 * np.asarray([wm[0], wm[1]])) / np.asarray([wm[0], wm[1]])
out = slide.warp_xy(idx, non_rigid=True, crop=False)
mapped = np.asarray(out) * np.asarray([wh[0], wh[1]]) + 0.5 * np.asarray([wh[0], wh[1]])
if np.allclose(mapped, pts, atol=1.0 + 2 * float(wh[0])):
    registration.kill_jvm()
    raise SystemExit("VALIS returned the identity: its registration raised an error that it caught itself (see tool.err)")
np.save(a.out + "/mapped.npy", mapped)
rigid = slide.warp_xy(idx, non_rigid=False, crop=False)
np.save(a.out + "/mapped_aux.npy", np.asarray(rigid) * np.asarray([wh[0], wh[1]]) + 0.5 * np.asarray([wh[0], wh[1]]))
registration.kill_jvm()
shutil.rmtree(dst, ignore_errors=True)
adapt.done(a.out, nonrigid=True, notes=f"VALIS 1.2.0 Valis(src, dst, {sorted(kw)}); register(); slide.warp_xy(non_rigid=True, crop=False); mapped_aux is the rigid stage only")
