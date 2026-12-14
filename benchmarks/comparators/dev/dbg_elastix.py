import sys, json, os
sys.path.insert(0, "common")
import numpy as np, adapt, itk, tifffile
inp = json.load(open(os.environ["CMP"] + "/work/set1_w2/crc_P1/inputs.json"))
mol, he = adapt.load(inp)
f = adapt.gray_u8(mol).astype(np.float32); m = adapt.gray_u8(he, invert=True).astype(np.float32)
def im(a, sp):
    x = itk.GetImageFromArray(np.ascontiguousarray(a)); x.SetSpacing([float(sp[0]), float(sp[1])]); return x
F, M = im(f, inp["mol_px_um"]), im(m, inp["he_px_um"])
variant = sys.argv[1]
po = itk.ParameterObject.New()
if variant in ("A", "B", "C"):
    b = po.GetDefaultParameterMap("bspline")
    if variant == "C":
        b["Registration"] = ["MultiResolutionRegistration"]; b["Metric"] = ["AdvancedMattesMutualInformation"]
    po.AddParameterMap(b)
else:
    po.AddParameterMap(po.GetDefaultParameterMap("affine")); po.AddParameterMap(po.GetDefaultParameterMap("bspline"))
nt = 1 if variant in ("B", "D") else 8
print(variant, nt, flush=True)
r, p = itk.elastix_registration_method(F, M, parameter_object=po, log_to_console=True, number_of_threads=nt)
print("done", variant)
