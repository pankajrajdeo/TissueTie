import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "common"))
import numpy as np
import adapt

a, inp = adapt.args()
if adapt.needs_fluorescence(inp, a.out, 'ACCREDIT'):
    raise SystemExit(0)
ACC = "<work>/comparators/src/ACCREDIT"
for p in (ACC, ACC + "/pipelines/dapi", ACC + "/registration", ACC + "/quality"):
    sys.path.insert(0, p)
os.environ.pop("ANTHROPIC_API_KEY", None)
import run_unified_agent as U

nat = inp.get("native")
he_f, mol_f = inp["he"], inp["mol"]
if a.setting == "native":
    if not nat or "planted" in inp["mol"]:
        adapt.not_applicable(a.out, "native files are not pre-oriented or planted; use the common-file setting for those")
        raise SystemExit(0)
    he_f, mol_f = nat["he_native"], nat["dapi_native"]
res = U.run_dapi(he_f, mol_f, a.out + "/accredit_out", {"sample_dir": a.out}, log=lambda m: print(m, flush=True))
if not res or "M_full" not in res:
    raise SystemExit("ACCREDIT DAPI pipeline returned no transform")
M = np.vstack([np.asarray(res["M_full"], float), [0, 0, 1]])
if a.setting == "native":
    he_um, mol_um = nat["he_native_um_per_px"], nat["dapi_native_um_per_px"]
    D = np.diag([he_um, he_um, 1.0]) @ M @ np.diag([1 / mol_um, 1 / mol_um, 1.0])
    done = dict(matrix_um=D.tolist())
else:
    done = dict(matrix_px=M.tolist())
adapt.done(a.out, **done, notes=f"ACCREDIT deterministic DAPI pipeline (run_dapi: ROI flip search, phase correlation; enhancement retry if QCS<0.65); rescue agent never called; M_full moving px to H&E px; own QCS {res.get('qcs')}; input files {'native' if a.setting == 'native' else 'common 2 um'}; affine part scored, its B-spline field is not", qcs=res.get("qcs"))
