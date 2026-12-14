import os, re, sys, copy
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "common"))
import numpy as np
import adapt

a, inp = adapt.args()
import itk

mol, he = adapt.load(inp)
fixed_np = adapt.gray_u8(mol).astype(np.float32)
moving_np = adapt.gray_u8(he, invert=adapt.he_invert(inp)).astype(np.float32)
wm, wh = inp["mol_px_um"], inp["he_px_um"]


def to_itk(arr, sp):
    im = itk.GetImageFromArray(np.ascontiguousarray(arr))
    im.SetSpacing([float(sp[0]), float(sp[1])])
    im.SetOrigin([0.0, 0.0])
    return im


fixed = to_itk(fixed_np, wm)
moving = to_itk(moving_np, wh)
po = itk.ParameterObject.New()
aff = po.GetDefaultParameterMap("affine")
bsp = po.GetDefaultParameterMap("bspline")
if a.setting == "recommended":
    aff["AutomaticTransformInitialization"] = ["true"]
    aff["AutomaticTransformInitializationMethod"] = ["CenterOfGravity"]
    aff["AutomaticScalesEstimation"] = ["true"]
po.AddParameterMap(aff)
po.AddParameterMap(bsp)
out = a.out
res, params = itk.elastix_registration_method(fixed, moving, parameter_object=po, log_to_console=False, log_to_file=True, output_directory=out, number_of_threads=1)

pts = np.load(a.points)
phys = pts - 0.5 * np.asarray([wm[0], wm[1]])
pf = out + "/pts.txt"
with open(pf, "w") as f:
    f.write(f"point\n{len(phys)}\n")
    for x, y in phys:
        f.write(f"{x:.6f} {y:.6f}\n")


def transform(par, tag):
    od = out + "/tx_" + tag
    os.makedirs(od, exist_ok=True)
    itk.transformix_pointset(moving, par, fixed_point_set_file_name=pf, output_directory=od)
    rows = []
    for line in open(od + "/outputpoints.txt"):
        m = re.search(r"OutputPoint\s*=\s*\[\s*([-\d.eE+]+)\s+([-\d.eE+]+)", line)
        rows.append([float(m.group(1)), float(m.group(2))])
    return np.asarray(rows) + 0.5 * np.asarray([wh[0], wh[1]])


mapped = transform(params, "all")
np.save(out + "/mapped.npy", mapped)
po1 = itk.ParameterObject.New()
po1.AddParameterMap(params.GetParameterMap(0))
np.save(out + "/mapped_aux.npy", transform(po1, "affine"))
adapt.done(out, nonrigid=True, notes=f"itk-elastix {itk.__version__} affine then bspline default maps, setting={a.setting}; one thread because the default b-spline map with the bending-energy metric segfaults with 8 threads (measured); fixed=mol (DAPI/density image), moving=he inverted grey; mapped_aux = affine stage only")
