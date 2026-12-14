import os, sys, shutil
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "common"))
import numpy as np
import adapt

a, inp = adapt.args()
from wsireg.wsireg2d import WsiReg2D
from wsireg.utils.shape_utils import invert_nonrigid_transforms

wm, wh = inp["mol_px_um"], inp["he_px_um"]
proj = a.out + "/wsireg_project"
shutil.rmtree(proj, ignore_errors=True)
os.makedirs(proj)
reg = WsiReg2D("p", proj)
reg.add_modality("mol", inp["mol"], image_res=float(wm[0]), preprocessing={"image_type": "BF" if inp.get("mol_kind") == "brightfield" else "FL"})
reg.add_modality("he", inp["he"], image_res=float(wh[0]), preprocessing={"image_type": "BF"})
params = ["rigid", "affine", "nl"] if a.setting == "recommended" else ["rigid"]
reg.add_reg_path("mol", "he", reg_params=params)
reg.register_images()
seq = reg.transformations["mol"]["full-transform-seq"]
invert_nonrigid_transforms(seq.reg_transforms_itk_order)
seq.set_output_spacing((float(wh[0]), float(wh[0])))
pts = np.load(a.points)
phys = pts - 0.5 * np.asarray([wm[0], wm[1]])
out = seq.transform_points(phys, px_idx=False, output_idx=False)
mapped = np.asarray(out)[:, :2] + 0.5 * np.asarray([wh[0], wh[1]])
np.save(a.out + "/mapped.npy", mapped)
shutil.rmtree(proj + "/.imcache_p", ignore_errors=True)
adapt.done(a.out, nonrigid=("nl" in params), notes=f"wsireg WsiReg2D add_reg_path(mol, he, reg_params={params}); mol FL, he BF preprocessing; points mapped with the transform sequence")
