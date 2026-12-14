import numpy as np

AFFINE_TOLERANCE_UM = 0.5
PROJECTIVE_TOLERANCE = 1e-12
AFFINE_COLUMNS = ["a11", "a12", "tx", "a21", "a22", "ty"]
EXPLORER_SOURCE = "10x Explorer alignment csv, the documented `check` route"
MAPPING_COLUMNS = (["section", "label", "tool", "setting", "start", "scored_stage", "v7_status", "v7_reason", "v7_matrix_source", "v7_projective_term", "v7_affine_fit_max_um"]
                   + AFFINE_COLUMNS + ["scored_vs_v7_p90_um", "scored_vs_v7_max_um"])
EXPRESSIBLE = "expressible"
NOT_A_V7_CELL = "not_a_v7_cell"


def to3(M):
    M = np.asarray(M, float)
    return M if M.shape == (3, 3) else np.vstack([M, [0, 0, 1]])


def apply(M, xy):
    M = to3(M)
    h = np.c_[xy, np.ones(len(xy))] @ M.T
    return h[:, :2] / h[:, 2:3]


def fit_affine(src, dst):
    A = np.c_[src, np.ones(len(src))]
    X, *_ = np.linalg.lstsq(A, dst, rcond=None)
    M = np.eye(3)
    M[:2, :2] = X[:2].T
    M[:2, 2] = X[2]
    return M


def derive(rdir, res, inp_run, layer, start):
    import os
    out = {"matrix_source": None, "matrix": None, "affine_fit_max_um": None, "projective_term": None, "reason": None}
    M = res.get("matrix_um")
    if M is not None:
        M = np.asarray(M, float)
        proj = float(max(abs(M[2, 0]), abs(M[2, 1])))
        out["projective_term"] = proj
        if start == "B":
            M = M @ to3(inp_run["base_um"])
        if proj > PROJECTIVE_TOLERANCE:
            mapped = apply(M, layer)
            A = fit_affine(layer, mapped)
            out["affine_surrogate_max_um"] = float(np.hypot(*(apply(A, layer) - mapped).T).max())
            out["reason"] = f"the stored matrix is a homography (projective term {proj:.3g}); `check` reads an affine record only"
            out["matrix_source"] = "matrix_um"
            return out
        out["matrix_source"] = "matrix_um" + (" composed with the start-B base" if start == "B" else "")
        out["matrix"] = to3(M)[:2].tolist()
        return out
    for name, label in (("mapped_aux.npy", "mapped_aux.npy: the tool's global affine stage"), ("mapped.npy", "mapped.npy")):
        f = f"{rdir}/{name}"
        if os.path.exists(f):
            tgt = np.load(f)
            if len(tgt) != len(layer):
                continue
            A = fit_affine(layer, tgt)
            err = float(np.hypot(*(apply(A, layer) - tgt).T).max())
            out["matrix_source"] = f"affine fitted to {label}"
            out["affine_fit_max_um"] = err
            if err > AFFINE_TOLERANCE_UM:
                out["reason"] = f"the stored mapping is not an affine map within {AFFINE_TOLERANCE_UM} um (largest departure {err:.3g} um)"
                return out
            out["matrix"] = A[:2].tolist()
            return out
    out["reason"] = "no global matrix and no stored mapped points"
    return out


def status_of(d):
    if d["matrix"] is not None:
        return EXPRESSIBLE
    if d["projective_term"] is not None and d["projective_term"] > PROJECTIVE_TOLERANCE:
        return "excluded_projective"
    if d["affine_fit_max_um"] is not None and d["affine_fit_max_um"] > AFFINE_TOLERANCE_UM:
        return "excluded_non_affine"
    return "excluded_no_matrix"


def stage_of(how):
    if how.startswith("mapped_scoring.npy"):
        return "final_mapping"
    if how.startswith("transform.json record applied"):
        return "final_mapping_warp"
    if how.startswith("transform.json affine"):
        return "stored_affine_record"
    if how.startswith("matrix_um applied as the full 3x3 homography"):
        return "matrix_um_homography"
    if how.startswith("matrix_um affine"):
        return "matrix_um"
    if how.startswith("sampled surrogate"):
        return "final_mapping_sampled"
    return "unknown"


def cell_affine(rdir, start):
    import json
    res = json.load(open(f"{rdir}/result.json"))
    inp_run = json.load(open(f"{rdir}/inputs_run.json"))
    layer = np.load(f"{rdir}/layer_raw.npy")
    return derive(rdir, res, inp_run, layer, start)


def affine_values(matrix):
    if matrix is None:
        return {c: "" for c in AFFINE_COLUMNS}
    M = np.asarray(matrix, float)[:2]
    return {c: repr(float(v)) for c, v in zip(AFFINE_COLUMNS, M.ravel())}
