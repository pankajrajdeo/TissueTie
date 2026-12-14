import numpy as np

from . import cost, frames
from .align import (FLEXIBILITY, RANK, _block, _kind, _order_of, _score, _within_root, apply, improvement, measure, strip,
                    tissue_residual)
from .offsets import MEASURED, WINDOW_UM
from .propose.nucleus_density import FIT, REPORT, SELECT
from .transforms import base_matrix, record_of

MIN_WINDOWS = {"translation": 8, "similarity": 12, "affine": 16}
ROUNDS = 2
HUBER_ITERATIONS = 5
HUBER_K = 1.345
STOP_UM = 0.1
FAMILIES = ("translation", "similarity", "affine")


def window_rows(result: dict) -> np.ndarray:
    kind = _kind(result)
    if kind is None:
        return np.zeros((0, 5))
    rows = []
    for unit in result["records"][kind]["units"]:
        if unit["state"] != MEASURED:
            continue
        corners = np.asarray(unit["windows"], float).reshape(-1, 2)
        centre = corners.mean(axis=0) + WINDOW_UM / 2
        rows.append((centre[0], centre[1], unit["offset"][0], unit["offset"][1], max(float(unit.get("matched") or 1), 1.0)))
    return np.array(rows, float).reshape(-1, 5)


def _design(xy: np.ndarray, family: str) -> np.ndarray:
    n = len(xy)
    x, y = xy[:, 0], xy[:, 1]
    one, zero = np.ones(n), np.zeros(n)
    if family == "translation":
        return np.block([[one[:, None], zero[:, None]], [zero[:, None], one[:, None]]])
    if family == "similarity":
        return np.block([[one[:, None], zero[:, None], x[:, None], -y[:, None]], [zero[:, None], one[:, None], y[:, None], x[:, None]]])
    return np.block([[one[:, None], zero[:, None], x[:, None], y[:, None], zero[:, None], zero[:, None]],
                     [zero[:, None], one[:, None], zero[:, None], zero[:, None], x[:, None], y[:, None]]])


def fit_correction(rows: np.ndarray, family: str) -> np.ndarray | None:
    """The 3x3 image-to-image correction of the given FAMILY fitted to the window offsets by iteratively reweighted least
    squares (Huber weights, scale 1.4826 times the median absolute residual, HUBER_ITERATIONS passes), weighted by the number
    of matched landmarks. None when fewer windows than the family needs."""
    if len(rows) < MIN_WINDOWS[family]:
        return None
    centre = rows[:, :2].mean(axis=0)
    xy = rows[:, :2] - centre
    target = np.r_[rows[:, 2], rows[:, 3]]
    count = np.r_[rows[:, 4], rows[:, 4]]
    design = _design(xy, family)
    weight = np.sqrt(count)
    robust = np.ones(len(target))
    solution = np.zeros(design.shape[1])
    for _ in range(HUBER_ITERATIONS):
        w = weight * np.sqrt(robust)
        solution, *_ = np.linalg.lstsq(design * w[:, None], target * w, rcond=None)
        resid = target - design @ solution
        scale = 1.4826 * np.median(np.abs(resid - np.median(resid)))
        scale = max(scale, 1e-6)
        z = np.abs(resid) / (HUBER_K * scale)
        robust = 1.0 / np.maximum(z, 1.0)
    out = np.eye(3)
    if family == "translation":
        linear, shift = np.zeros((2, 2)), solution[:2]
    elif family == "similarity":
        linear, shift = np.array([[solution[2], -solution[3]], [solution[3], solution[2]]]), solution[:2]
    else:
        linear, shift = np.array([[solution[2], solution[3]], [solution[4], solution[5]]]), solution[:2]
    out[:2, :2] = np.eye(2) + linear
    out[:2, 2] = shift - linear @ centre
    return out


def max_displacement(correction: np.ndarray, box: np.ndarray) -> float:
    corners = np.array([[box[0], box[1]], [box[2], box[1]], [box[2], box[3]], [box[0], box[3]], [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]])
    moved = corners @ correction[:2, :2].T + correction[:2, 2]
    return float(np.hypot(*(moved - corners).T).max())


def turn_scale(record: dict) -> dict:
    a = base_matrix(record_of(record))[:2, :2]
    sv = np.linalg.svd(a, compute_uv=False)
    u, _, vt = np.linalg.svd(a)
    rot = u @ vt
    stretch = rot.T @ a
    return {"rotation_deg": round(float(np.degrees(np.arctan2(a[1, 0], a[0, 0]))), 4),
            "scale": round(float(np.sqrt(abs(np.linalg.det(a)))), 6),
            "singular_values": [round(float(v), 6) for v in sv],
            "anisotropy": round(float(sv[0] / sv[1]), 6),
            "shear": round(float(stretch[0, 1] / max(stretch[0, 0], 1e-9)), 6)}


def offset_field(result: dict) -> dict:
    rows = window_rows(result)
    if not len(rows):
        return {"n_windows": 0, "median_um": None, "p90_um": None}
    length = np.hypot(rows[:, 2], rows[:, 3])
    return {"n_windows": int(len(rows)), "median_um": round(float(np.median(length)), 3),
            "p90_um": round(float(np.percentile(length, 90)), 3)}


def polish(pyr, tissue, layer_xy, nuclei_xy, transform, *, settings, pairing: str, unit: str, seed: int = 0,
           report: bool = True) -> dict | None:
    """A last refinement of an accepted transform from the offsets of the FIT windows. Each round fits a translation, a
    similarity and an affine correction to the measured window offsets, measures each on the SELECT windows and keeps the
    simplest one whose paired block-bootstrap gain on the windows both read has a lower bound above zero; at most ROUNDS rounds,
    stopping when the correction moves no point of the tissue box by STOP_UM. Returns None when nothing is accepted, else the
    polished transform, its REPORT measurement (none when REPORT is false: the caller reads REPORT once on the final record) and a
    `polish` block."""
    record = record_of(transform)
    if record.get("warp"):
        return None
    land = nuclei_xy if nuclei_xy is not None and len(nuclei_xy) else layer_xy
    ys, xs = np.flatnonzero(tissue.mask.any(axis=1)), np.flatnonzero(tissue.mask.any(axis=0))
    if not len(ys):
        return None
    box = np.array([xs[0], ys[0], xs[-1] + 1, ys[-1] + 1], float) * tissue.um_per_px

    def run(rec, part, **kw):
        with cost.stage("polish_measure"):
            return measure(pyr, apply(rec, layer_xy), None if nuclei_xy is None else apply(rec, nuclei_xy), tissue,
                           pairing=pairing, unit=unit, settings=settings, seed=seed, part=part, outline=False,
                           **kw)

    current, root, accepted, blocks = record, record, [], []
    before = after = base_select = None
    for _ in range(ROUNDS):
        fit = run(current, FIT, keep_records=True)
        rows = window_rows(fit)
        if base_select is None:
            base_select = run(current, SELECT, keep_records=True)
            before = offset_field(base_select)
        tried = [{"candidate": "polish", "flexibility": -1, "tier": base_select["tier"], "score": list(_score(base_select)),
                  "transform": current}]
        selects, corrections = [base_select], [None]
        for family in FAMILIES:
            with cost.stage("polish_fit"):
                fixed = fit_correction(rows, family)
            if fixed is None:
                continue
            rec = frames.compose(fixed, current)
            r = run(rec, SELECT, keep_records=True)
            tried.append({"candidate": f"polish+{family}", "flexibility": FLEXIBILITY[family], "tier": r["tier"],
                          "score": list(_score(r)), "transform": rec, "family": family, "displacement_um": max_displacement(fixed, box)})
            selects.append(r)
        if len(tried) == 1:
            break
        with cost.stage("polish_decide"):
            pick = _within_root(tried, selects, list(range(len(tried))), seed)
        if pick == 0:
            break
        chosen = tried[pick]
        with cost.stage("polish_decide"):
            gain = improvement(base_select, selects[pick], seed, common=True, rivals=len(tried) - 1)
        blocks.append({"family": chosen["family"], "n_fit_windows": int(len(rows)),
                       "gain_lower_um": None if gain["lower_um"] is None else round(float(gain["lower_um"]), 3),
                       "max_displacement_um": round(chosen["displacement_um"], 3)})
        current = record_of(chosen["transform"])
        after = offset_field(selects[pick])
        base_select = selects[pick]
        accepted.append(chosen)
        if chosen["displacement_um"] < STOP_UM:
            break
    if not accepted:
        return None
    published = None
    if report:
        published = strip(run(current, REPORT, settle=True))
        with cost.stage("polish_tissue_residual"):
            published["tissue"] = tissue_residual(apply(current, layer_xy), tissue)
    return {"transform": current, "result": published,
            "polish": {"rounds": blocks, "windows": "fit rows, select decision, report published",
                       "root": turn_scale(root), "polished": turn_scale(current),
                       "select_offsets_before": before, "select_offsets_after": after}}
