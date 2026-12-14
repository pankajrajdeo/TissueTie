import copy
import hashlib
import threading
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.spatial import Delaunay, cKDTree

from .transforms import apply_transform, base_matrix, record_of

from . import cost, frames, threads
from .offsets import (BOOT_LEVEL, GATES_UM, INCONCLUSIVE, MEASURED, MIN_WINDOW_POINTS, NEIGHBOUR_MIN, NEIGHBOUR_RADIUS_UM,
                      NEIGHBOUR_THRESHOLD, NOT_MEASURABLE, SEARCH_UM, blocks_of, comparison_squares, group_windows,
                      gates_for, layer_spacing, neighbour_reference, order_quantile, paired_gain, peak_profile, summarise, union_gain,
                      window_comparison, window_offset)
from .offsets import match as _match
from .offsets import sentence, shown
from .stain import FeatureSettings, hed
from .propose.footprint import coarse_candidates, scale_candidates
from .propose.geometry import _resample, occupancy
from .propose.nucleus_density import (FIT, HELD_OUT, REFINE_SEARCH_UM, REPORT, SELECT, SHIFT_Z, WINDOW_UM,
                                      _correlation, _density, _he_nuclei, _he_nuclei_multiscale, _windows, in_part, refinements, set_name,
                                      window_shifts)
from .propose.warp import (LARGE_WARP_SHARE, WARP_MAX_STRAIN, WARP_SEARCH_UM, WARP_WINDOWS, warp_candidate,
                           warp_effect, warp_support)
from .pyramid import Pyramid
from .tissue import PADDING, TissueMask, _distance, _drop_small, dilate, erode, fill_holes

N_WINDOWS = 16
WINDOW_COVERED_SHARE_MIN = 0.75
UNREAD_SHARE_MAX = 0.15
PASSED_SHARE_MIN = 0.9
MIN_WINDOWS = 3
MIN_BLOCKS = 2
CAPTURE_FRAGMENT_MIN_SHARE = 0.05
SHARE_ON_TISSUE_MIN = 0.8
CROSS_CHECK_WINDOWS = 60
CROSS_CHECK_REACH_UM = 20.0
CROSS_CHECK_UM_PER_PX = 0.5
CROSS_CHECK_TOLERANCE_UM = 2.0
CROSS_CHECK_SMOOTH_UM = 1.0
CROSS_CHECK_SHARPNESS_MIN = 3.0
UNREAD_COMPARE_MAX = 0.10
PROFILE_REACH_UM = 40.0
COARSE_KEEP = 8
COARSE_MIN_KEEP = 2
COARSE_TIE_RATIO = 0.98
MAX_MEASURED = 6
OUTLINE_USED_MIN = 0.1
OUTLINE_REACH_PITCHES = 1.5
RANK = {"pending": 0, "tissue_verified": 1, "nucleus_verified": 2}
RANK_COVERED_MIN = 0.5
READ_MIN = 1 / 3
START_RIVAL_COVERED_MIN = 0.5
FLEXIBILITY = {"translation": 0, "similarity": 1, "affine": 2, "warp": 3}
PART_NAMES = {None: "all", FIT: "fit", HELD_OUT: "unseen", SELECT: "select", REPORT: "report"}


class AlignmentRefused(ValueError):
    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


apply = apply_transform


def _unread_max(settings) -> float:
    return float(getattr(settings, "unread_share_max", UNREAD_SHARE_MAX))


def _shares(settings) -> tuple[float, float, float, float]:
    return (float(settings.nucleus_residual_um), float(settings.tissue_residual_um),
            float(getattr(settings, "window_covered_share_min", WINDOW_COVERED_SHARE_MIN)),
            float(getattr(settings, "passed_share_min", PASSED_SHARE_MIN)))


def tissue_windows(tissue: TissueMask, part: int | None = None) -> list[tuple[float, float]]:
    """Every WINDOW_UM window of the image whose centre is in the tissue mask (one set of the checkerboard with
    PART): the same windows whatever transform is measured, so two transforms can be compared on one sample."""
    m, u, w = tissue.mask, tissue.um_per_px, WINDOW_UM
    ny, nx = int(np.ceil(m.shape[0] * u / w)), int(np.ceil(m.shape[1] * u / w))
    out = []
    for cy in range(ny):
        for cx in range(nx):
            if part is not None and not in_part(cx, cy, part):
                continue
            ys, xs = int((cy + 0.5) * w / u), int((cx + 0.5) * w / u)
            if ys < m.shape[0] and xs < m.shape[1] and m[ys, xs]:
                out.append((cx * w, cy * w))
    return out


def _set_unit(recs: dict, g: list, res: dict, u: int, resolved: bool = False) -> None:
    for i in g:
        recs["state"][i], recs["unit_of"][i], recs["reason"][i] = res["state"], u, res.get("reason", "")
        recs["resolved"][i] = resolved
        recs["method"][i] = "neighbour_median" if resolved else res.get("method", FIRST_READ)
        if res["state"] == MEASURED:
            recs["err"][i], recs["offset"][i] = res["err"], res["offset"]
        else:
            recs["err"][i] = np.nan if res["state"] == NOT_MEASURABLE else np.inf
            recs["offset"][i] = np.nan


FIRST_READ, GATE_LADDER, MULTI_SCALE = "first_read", "gate_ladder", "multi_scale"


def _without_agreement(res: dict) -> bool:
    return res["state"] == INCONCLUSIVE and str(res.get("reason", "")).startswith("No clear agreement")


def retest(pyr: Pyramid, recs: dict, groups: list, tile_sets: list, scope: list) -> dict:
    """Every pool the first read left inconclusive for want of agreement is read again, rung by rung, under the same
    agreement rule: first with the gate ladder that follows the landmarks' own spacing (`offsets.gates_for`, only where it
    differs from the first read's), then with the scale-space nucleus detector (`detect_nuclei_multiscale`, which holds a
    window full of nuclei to the section's quiet level). A pool a rung measures records that rung as its `method` and
    carries the nuclei that measured it into the tiles the neighbour test uses; a pool the first read measured is never
    read again."""
    todo = [u for u, r in enumerate(recs["units"]) if _without_agreement(r)]

    def again(u):
        gates = gates_for(layer_spacing(tile_sets[u]))
        if gates != GATES_UM:
            res = window_offset(tile_sets[u], gates=gates)
            if res["state"] == MEASURED:
                return tile_sets[u], {**res, "method": GATE_LADDER}
        tiles = [(_he_nuclei_multiscale(pyr, scope[i][0], scope[i][1], SEARCH_UM), scope[i][3], scope[i][0], scope[i][1])
                 for i in groups[u]]
        res = window_offset(tiles, gates=gates)
        return tiles, ({**res, "method": MULTI_SCALE} if res["state"] == MEASURED else None)

    by = {GATE_LADDER: 0, MULTI_SCALE: 0}
    for u, (tiles, res) in zip(todo, threads.pmap(again, todo)):
        if res is not None and res["state"] == MEASURED:
            recs["units"][u] = {**res, "windows": recs["units"][u]["windows"]}
            tile_sets[u] = tiles
            _set_unit(recs, groups[u], res, u)
            by[res["method"]] += 1
    return by


def neighbour_test(recs: dict, groups: list, tile_sets: list, scope_xy: np.ndarray) -> dict:
    """One pass of the normalised median test over the pools' offsets (units of RECS). A measured pool whose offset
    differs from the median of its measured neighbours (within NEIGHBOUR_RADIUS_UM, at least NEIGHBOUR_MIN, of this
    set of windows only) by more than NEIGHBOUR_THRESHOLD normalised residuals is suspect. Each suspect or inconclusive
    pool is then tried once at the median offset of the neighbours that were not suspect: refined there under the
    same agreement rule it is measured and flagged `resolved_by_neighbours`, otherwise it is inconclusive. Nothing is
    fitted from the neighbours; the windows of one set are never mixed with another set's."""
    units = recs["units"]
    centres = np.array([np.mean([scope_xy[i] + WINDOW_UM / 2 for i in g], axis=0) for g in groups], float).reshape(-1, 2)
    st = np.array([u["state"] for u in units], int)
    off = np.array([u["offset"] if u["state"] == MEASURED else (np.nan, np.nan) for u in units], float).reshape(-1, 2)
    ref = neighbour_reference(centres, off, st == MEASURED)
    suspect = (st == MEASURED) & (ref["residual"] > NEIGHBOUR_THRESHOLD)
    inconclusive = st == INCONCLUSIVE
    clean = neighbour_reference(centres, off, (st == MEASURED) & ~suspect)
    tried = {"suspect": int(suspect.sum()), "inconclusive": int(inconclusive.sum()), "resolved_suspect": 0,
             "resolved_inconclusive": 0, "unresolved_suspect": 0, "unresolved_inconclusive": 0, "untested": 0}
    for u in np.flatnonzero(suspect | inconclusive):
        kind = "suspect" if suspect[u] else "inconclusive"
        if clean["count"][u] < NEIGHBOUR_MIN or np.isnan(clean["median"][u]).any():
            tried["untested"] += 1
            if suspect[u]:
                res = {"state": INCONCLUSIVE, "reason": "An offset the neighbours do not support, and too few clean "
                       "neighbours to test another."}
                _set_unit(recs, groups[u], res, u)
                units[u] = {"n_points": units[u].get("n_points"), "n_nuclei": units[u].get("n_nuclei"), **res,
                            "windows": units[u]["windows"]}
            continue
        res = window_offset(tile_sets[u], start=clean["median"][u])
        if res["state"] == MEASURED:
            _set_unit(recs, groups[u], res, u, resolved=True)
            units[u] = {**res, "windows": units[u]["windows"], "resolved_by_neighbours": True}
            tried["resolved_" + kind] += 1
        else:
            res = {**res, "state": INCONCLUSIVE, "reason": "An offset the neighbours do not support, and none agrees at "
                   "theirs." if kind == "suspect" else res.get("reason", "")}
            _set_unit(recs, groups[u], res, u)
            units[u] = {**res, "windows": units[u]["windows"]}
            tried["unresolved_" + kind] += 1
    return tried


RECORDS_CACHE_MAX = 12
_RECORDS: dict = {}
_RECORDS_LOCK = threading.Lock()


def window_records(pyr: Pyramid, points_img: np.ndarray, windows, *, comparison: bool = False,
                   neighbours: bool = True, rungs: bool = True) -> dict:
    base = (id(pyr), _digest(points_img), tuple(map(tuple, np.asarray(windows, float).reshape(-1, 2).tolist())))
    key = (*base, comparison, neighbours, rungs)
    with _RECORDS_LOCK:
        hit = _RECORDS.get(key) or (_RECORDS.get((*base, True, neighbours, rungs)) if not comparison else None)
    if hit is not None:
        cost.add("window_records_cache_hit", 0.0)
        return hit[0]
    out = _window_records(pyr, points_img, windows, comparison=comparison, neighbours=neighbours, rungs=rungs)
    with _RECORDS_LOCK:
        if len(_RECORDS) >= RECORDS_CACHE_MAX:
            _RECORDS.pop(next(iter(_RECORDS)))
        _RECORDS[key] = (out, pyr)
    return out


def _window_records(pyr: Pyramid, points_img: np.ndarray, windows, *, comparison: bool = False,
                    neighbours: bool = True, rungs: bool = True) -> dict:
    """What the residual check reads per window: for every window with landmarks of the layer in it, the systematic offset
    (`offsets.window_offset`) of those landmarks against the H&E nuclei, or why there is none. A window too sparse to
    be measured on its own is pooled with the nearest unused sparse windows of WINDOWS (never windows outside the
    list, so a held-out set grows only into itself) until the pool holds enough landmarks or spans more than
    GROW_SIDES sides. With NEIGHBOURS the offsets then go through one pass of the neighbour test (`neighbour_test`).
    Arrays over the in-scope windows: x, y, state, err (offset length, inf for an inconclusive window, nan for one not
    measurable), offset, block, unit_of, reason, resolved; and the units."""
    margin, w = SEARCH_UM, WINDOW_UM
    cell = np.floor(points_img / w).astype(np.int64)
    key = cell[:, 0] * 1_000_003 + cell[:, 1]
    order = np.argsort(key, kind="stable")
    sorted_key = key[order]
    held = []
    for x0, y0 in windows:
        k = int(round(x0 / w)) * 1_000_003 + int(round(y0 / w))
        lo, hi = np.searchsorted(sorted_key, k, "left"), np.searchsorted(sorted_key, k, "right")
        if hi > lo:
            held.append((x0, y0, order[lo:hi]))
    found = threads.pmap(lambda h: _he_nuclei(pyr, h[0], h[1], margin), held)
    scope = [(h[0], h[1], nuc, points_img[h[2]]) for h, nuc in zip(held, found)]
    enough = [len(s[3]) >= MIN_WINDOW_POINTS and len(s[2]) >= MIN_WINDOW_POINTS for s in scope]
    sparse = [i for i, e in enumerate(enough) if not e]
    groups = [[i] for i, e in enumerate(enough) if e]
    groups += [[sparse[k] for k in g] for g in group_windows(
        [scope[i][:2] for i in sparse], [len(scope[i][3]) for i in sparse], [len(scope[i][2]) for i in sparse])]
    n = len(scope)
    n_points = np.array([len(sc[3]) for sc in scope], int)
    xy = np.array([s[:2] for s in scope], float).reshape(-1, 2)
    recs = {"x": xy[:, 0], "y": xy[:, 1], "state": np.zeros(n, int), "err": np.full(n, np.nan),
            "offset": np.full((n, 2), np.nan), "unit_of": np.zeros(n, int), "reason": [""] * n,
            "resolved": np.zeros(n, bool), "method": [FIRST_READ] * n, "n_points": n_points, "block": blocks_of(xy) if n else np.zeros(0, int),
            "units": []}
    tiles_info = []
    tile_sets = [[(scope[i][2], scope[i][3], scope[i][0], scope[i][1]) for i in g] for g in groups]
    for u, (g, res) in enumerate(zip(groups, threads.pmap(window_offset, tile_sets))):
        recs["units"].append({**res, "windows": [scope[i][:2] for i in g]})
        _set_unit(recs, g, res, u)
    recs["retest"] = retest(pyr, recs, groups, tile_sets, scope) if rungs else {}
    recs["neighbour_test"] = None
    if neighbours and groups:
        recs["neighbour_test"] = neighbour_test(recs, groups, tile_sets, xy)
    if comparison:
        for u, g in enumerate(groups):
            if recs["units"][u]["state"] != NOT_MEASURABLE:
                for nuc, pts, x0, y0 in tile_sets[u]:
                    tiles_info.append(window_comparison(nuc, pts, (x0 + w / 2, y0 + w / 2)))
    recs["comparison_tiles"] = tiles_info
    return recs


def cross_check(pyr: Pyramid, points_img: np.ndarray, windows, seed: int = 0, reach_um: float = CROSS_CHECK_REACH_UM) -> dict:
    """The haematoxylin signal of the H&E sampled at the layer's landmarks over a grid of shifts (+-CROSS_CHECK_REACH_UM)
    and pooled over up to CROSS_CHECK_WINDOWS windows holding landmarks: where it peaks and how sharp the peak is. It
    uses no nucleus detector."""
    w, um = WINDOW_UM, CROSS_CHECK_UM_PER_PX
    reach = int(round(reach_um / um))
    margin = reach_um + 4.0
    big = w + 2 * margin
    size = int(round(big / um))
    cell = np.floor(points_img / w).astype(np.int64)
    keys, counts = np.unique(cell, axis=0, return_counts=True)
    have = {tuple(k) for k, c in zip(keys, counts) if c >= MIN_WINDOW_POINTS}
    pool = [(x0, y0) for x0, y0 in windows if (int(round(x0 / w)), int(round(y0 / w))) in have]
    if len(pool) > CROSS_CHECK_WINDOWS:
        pool = [pool[i] for i in sorted(np.random.default_rng(seed).choice(len(pool), CROSS_CHECK_WINDOWS, replace=False))]
    total, used = None, 0
    for x0, y0 in pool:
        origin = np.array([x0 - margin, y0 - margin])
        img = pyr.read_um(origin[0], origin[1], big, big, size, size)
        h = hed(img)[..., 0]
        h[img.max(axis=-1) <= PADDING] = 0
        h = ndimage.gaussian_filter(h, CROSS_CHECK_SMOOTH_UM / um)
        sel = (np.floor(points_img / w).astype(int) == [round(x0 / w), round(y0 / w)]).all(axis=1)
        d = _density((points_img[sel] - origin) / um - 0.5, size, 0.0)
        win = _correlation(h, d, reach)
        total = win if total is None else total + win
        used += 1
    if total is None:
        return {"measured": False, "n_windows": 0}
    prof = peak_profile(total, reach)
    if prof["sharpness"] < CROSS_CHECK_SHARPNESS_MIN:
        return {"measured": False, "n_windows": used, "sharpness": prof["sharpness"], "reach_um": reach_um,
                "reason": f"The haematoxylin profile has no peak (sharpness {prof['sharpness']:g}, the check needs "
                          f"{CROSS_CHECK_SHARPNESS_MIN:g})."}
    return {"measured": True, "n_windows": used, "peak_offset_um": [round(v * um, 3) for v in prof["offset"]],
            "sharpness": prof["sharpness"], "reach_um": reach_um,
            "method": "haematoxylin signal at the landmarks over shifts; no nucleus detector"}


def nucleus_residual(pyr: Pyramid, points_img: np.ndarray, tissue: TissueMask, *, seed: int = 0,
                     nuclei: bool = False, features: FeatureSettings = FeatureSettings(),
                     part: int | None = None, windows=None, keep_records: bool = False, settings=None,
                     settle: bool = False, comparison: bool = False, neighbours: bool = True) -> dict:
    """The offset of layer landmarks (NUCLEI: nucleus centroids; otherwise cell centroids) against the H&E nuclei, window
    by window (`window_records`). Every in-tissue window of WINDOWS that holds landmarks is passed, failed or not
    measurable. The section's registration error is the median and observed 90th percentile of the window offset
    lengths (a failed window counts as beyond every limit); covered_share is the share of windows that are measurable
    and passed_share, at the nucleus and the tissue limit, the share of those within it. The matched distances of the
    nuclei pairs under the transform as given are reported as scatter (they include detector noise) and never
    set a tier. Cell centroids are not nuclei: their route can verify tissue-level alignment only.
    WINDOWS: a list of window corners, "all" for every in-tissue window of PART, or None for N_WINDOWS drawn with SEED
    among the densest."""
    every = isinstance(windows, str)
    if windows is None:
        windows = _windows(points_img, tissue, N_WINDOWS, seed, part)
    elif every:
        windows = tissue_windows(tissue, part)
    recs = window_records(pyr, points_img, windows, comparison=comparison and nuclei, neighbours=neighbours)
    unread = capture = None
    if part in (None, REPORT) and every:
        sets = [recs]
        if part == REPORT:
            sets += [window_records(pyr, points_img, tissue_windows(tissue, p), neighbours=neighbours)
                     for p in (FIT, SELECT)]
        unread = largest_unread(sets)
        capture = capture_account(points_img, tissue, sets, _shares(settings or _Defaults)[2])
    return section_block(recs, nuclei, settings, seed, keep_records=keep_records, settle=settle, comparison=comparison,
                         unread=unread, other_sets=sets[1:] if unread is not None else None, capture=capture)


STATE_NAMES = {NOT_MEASURABLE: "not_measurable", INCONCLUSIVE: "inconclusive", MEASURED: "measured"}


def window_map(recs: dict, nuc_um: float, tis_um: float) -> list[dict]:
    """One entry per in-scope window: its index (x * window_um is the left edge), state, the landmarks in it, its
    systematic offset vector and length (null unless measured), whether it passed at each level, whether it is a
    REPORT window, the set it belongs to (fit, select or report), and the number of the pool it was measured in."""
    w = WINDOW_UM
    out = []
    for i in range(len(recs["x"])):
        cx, cy = int(round(recs["x"][i] / w)), int(round(recs["y"][i] / w))
        st = int(recs["state"][i])
        length = float(recs["err"][i]) if st == MEASURED else None
        out.append({"x": cx, "y": cy, "size_um": w, "state": STATE_NAMES[st], "n_points": int(recs["n_points"][i]),
                    "offset_um": [round(float(v), 3) for v in recs["offset"][i]] if st == MEASURED else None,
                    "length_um": None if length is None else round(length, 3),
                    "passed_nucleus_level": bool(st == MEASURED and length <= nuc_um),
                    "passed_tissue_level": bool(st == MEASURED and length <= tis_um),
                    "report": bool(in_part(cx, cy, REPORT)), "set": set_name(cx, cy), "pool": int(recs["unit_of"][i]),
                    "resolved_by_neighbours": bool(recs["resolved"][i]),
                    "method": recs["method"][i] if st == MEASURED else None,
                    "reason": recs["reason"][i] if st != MEASURED else None})
    return out


def capture_account(points_img: np.ndarray, tissue: TissueMask, sets: list[dict], cover_min: float) -> dict:
    """What the layer's capture reaches, in three denominators: the tissue windows inside the footprint of the layer
    (SUPPORT, one window beyond an occupied window), the windows holding enough landmarks and nuclei to be read
    (REACHABLE) and the windows measured. The footprint is split into fragments (occupied windows within two windows of
    each other); a fragment holding at least CAPTURE_FRAGMENT_MIN_SHARE of the landmarks is placed when it has tissue in
    its footprint and COVER_MIN of its readable windows are measured. `whole_capture` is true for a single fragment and
    when every such fragment is placed: a layer with a piece moved off the tissue loses it, while a layer that
    covers only part of the section does not."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree

    w = WINDOW_UM
    cells, count = np.unique(np.floor(np.asarray(points_img, float) / w).astype(np.int64), axis=0, return_counts=True)
    if not len(cells):
        return {"n_fragments": 0, "n_major_fragments": 0, "fragments": [], "support_windows": 0, "reachable_windows": 0,
                "measured_windows": 0, "tissue_windows": 0, "whole_capture": False}
    tree = cKDTree(cells)
    pairs = np.array(sorted(tree.query_pairs(2.0, p=np.inf)), int).reshape(-1, 2)
    graph = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(cells),) * 2)
    n_frag, label = connected_components(graph, directed=False)
    tissue_cells = np.array([(int(round(x / w)), int(round(y / w))) for x, y in tissue_windows(tissue)], int).reshape(-1, 2)
    owner = np.full(len(tissue_cells), -1)
    if len(tissue_cells):
        dist, near = tree.query(tissue_cells, p=np.inf)
        owner = np.where(dist <= 1.0, label[near], -1)
    state = {}
    for recs in sets:
        for x, y, st in zip(recs["x"], recs["y"], recs["state"]):
            state[(int(round(x / w)), int(round(y / w)))] = int(st)
    fragments = [{"points": int(count[label == f].sum()), "support_windows": int((owner == f).sum()),
                  "reachable_windows": 0, "measured_windows": 0} for f in range(n_frag)]
    for key, st in state.items():
        _, at = tree.query(key)
        f = fragments[label[at]]
        f["reachable_windows"] += int(st in (MEASURED, INCONCLUSIVE))
        f["measured_windows"] += int(st == MEASURED)
    total = float(count.sum())
    for f in fragments:
        f["major"] = bool(f["points"] / total >= CAPTURE_FRAGMENT_MIN_SHARE)
        f["placed"] = bool(f["support_windows"] > 0 and f["reachable_windows"] > 0
                           and f["measured_windows"] / f["reachable_windows"] >= cover_min)
    major = [f for f in fragments if f["major"]]
    reach, done = sum(f["reachable_windows"] for f in fragments), sum(f["measured_windows"] for f in fragments)
    support = int((owner >= 0).sum())
    return {"n_fragments": n_frag, "n_major_fragments": len(major), "fragments": major, "support_windows": support,
            "reachable_windows": int(reach), "measured_windows": int(done), "tissue_windows": int(len(tissue_cells)),
            "reachable_of_support": round(reach / support, 4) if support else 0.0,
            "measured_of_reachable": round(done / reach, 4) if reach else 0.0,
            "measured_of_support": round(done / support, 4) if support else 0.0,
            "whole_capture": bool(len(major) <= 1 or all(f["placed"] for f in major))}


def largest_unread(sets: list[dict]) -> dict:
    """The largest 8-connected group of inconclusive windows over the windows of every pool in SETS (window records), as a
    share of the windows with enough landmarks; a window that holds too few landmarks is not unread, it is empty."""
    from scipy import ndimage

    state = {}
    for recs in sets:
        for x, y, st in zip(recs["x"], recs["y"], recs["state"]):
            state[(int(round(x / WINDOW_UM)), int(round(y / WINDOW_UM)))] = int(st)
    read = sum(1 for st in state.values() if st in (MEASURED, INCONCLUSIVE))
    keys = [k for k, st in state.items() if st == INCONCLUSIVE]
    if not keys or not read:
        return {"share": 0.0, "windows": 0, "n_windows": int(read), "inconclusive_share": 0.0}
    xs, ys = [k[0] for k in keys], [k[1] for k in keys]
    grid = np.zeros((max(ys) - min(ys) + 1, max(xs) - min(xs) + 1), int)
    grid[np.array(ys) - min(ys), np.array(xs) - min(xs)] = 1
    lab, n = ndimage.label(grid, structure=np.ones((3, 3)))
    big = int(np.bincount(lab.ravel())[1:].max())
    return {"share": round(big / read, 4), "windows": big, "n_windows": int(read),
            "inconclusive_share": round(len(keys) / read, 4)}


def section_block(recs: dict, nuclei: bool, settings=None, seed: int = 0, *, keep_records: bool = False,
                  settle: bool = False, comparison: bool = False, unread: dict | None = None, other_sets: list | None = None,
                  capture: dict | None = None) -> dict:
    """The measurement block of a section from its window records (`window_records`)."""
    nuc_um, tis_um, cover_min, _ = _shares(settings or _Defaults)
    sm = summarise(recs, (nuc_um, tis_um), seed, bootstrap=settle)
    base = {"method": "nucleus centroids" if nuclei else "cell centroids", "n_windows": sm["n_windows"],
            "n_measurable": sm["n_measurable"], "n_measured": sm["n_measured"],
            "n_inconclusive": sm["n_inconclusive"], "n_ambiguous": sm["n_ambiguous"],
            "n_resolved_by_neighbours": int(recs["resolved"].sum()),
            "n_read_by_method": {m: int(sum(x == m and st == MEASURED for x, st in zip(recs["method"], recs["state"])))
                                 for m in (GATE_LADDER, MULTI_SCALE)}, "neighbour_test": recs.get("neighbour_test"),
            "covered_share": sm["covered_share"], "inconclusive_share": sm["inconclusive_share"],
            "passed_share_nucleus_level": sm["passed_share"][0] or 0.0,
            "passed_share_tissue_level": sm["passed_share"][1] or 0.0, "window_um": WINDOW_UM,
            "observed_p90_um": None if sm["p90_um"] is None else round(float(sm["p90_um"]), 2)}
    ok = recs["state"] == MEASURED
    pools = [u for u in recs.get("units", []) if u["state"] == MEASURED] if "units" in recs else None
    base["n_measured_pools"] = int(sm["n_measured"] if pools is None else len(pools))
    base["n_measured_blocks"] = int(len(np.unique(recs["block"][ok]))) if ok.any() else 0
    if capture is not None:
        base["capture"] = capture
    base["window_map"] = window_map(recs, nuc_um, tis_um) + [e for r in other_sets or [] for e in window_map(r, nuc_um, tis_um)]
    if unread is not None:
        base["largest_unread_share"] = unread["share"]
        base["largest_unread_windows"] = unread["windows"]
        base["unread_share_all_pools"] = unread["inconclusive_share"]
    extra = {"_records": {**recs, "boot": sm.get("_boot_p90")}} if keep_records else {}
    measured = bool(sm["covered_share"] >= cover_min and base["n_measured_pools"] >= MIN_WINDOWS
                    and base["n_measured_blocks"] >= MIN_BLOCKS
                    and (unread is None or unread["share"] <= _unread_max(settings or _Defaults))
                    and (capture is None or capture["whole_capture"]))
    if not measured:
        return {**base, **extra, "measured": False, "residual_p90_um": None, "censored": None, "shift_um": None,
                "reason": pending_reason(base, settings or _Defaults)}
    units = [u for u in recs["units"] if u["state"] == MEASURED]
    dist = np.concatenate([u["distances"] for u in units]) if units else np.zeros(0)
    matched = int(sum(u["matched"] for u in units))
    n_pts = int(sum(u["n_points"] for u in units))
    shift = np.median(recs["offset"][ok], axis=0) if ok.any() else np.zeros(2)
    p90, median = sm["p90_um"], sm["median_um"]
    out = {**base, **extra, "measured": True, "residual_p90_um": round(float(p90), 2),
           "residual_p50_um": round(float(median), 2),
           "n_landmarks": matched, "matched_share": round(matched / max(n_pts, 1), 4),
           "scatter_median_um": round(float(np.median(dist)), 2) if len(dist) else None,
           "scatter_p90_um": round(float(np.percentile(dist, 90)), 2) if len(dist) else None,
           "shift_um": [round(float(v), 2) for v in shift], "censored": bool(not nuclei),
           "registration_error_um": {"median": round(float(median), 2), "p90": round(float(p90), 2),
                                     "inconclusive_share": sm["inconclusive_share"], "reach_um": SEARCH_UM}}
    if not nuclei:
        out["censor_reason"] = "cell centroids are not nuclei: tissue level at best"
    if settle and "p90_interval_um" in sm:
        out["p90_interval_um"], out["median_interval_um"] = sm["p90_interval_um"], sm["median_interval_um"]
        out["n_blocks"], out["resamples"] = sm["n_blocks"], sm["resamples"]
    if comparison and nuclei:
        out["comparison"] = comparison_squares(recs["comparison_tiles"])
    return out


class _Defaults:
    nucleus_residual_um = 3.0
    tissue_residual_um = 28.0


def _edge(m: np.ndarray) -> np.ndarray:
    return m & ~erode(m, 1.0)


DISTANCE_MARGIN_PX = 64


def _distance_to(target: np.ndarray, iy: np.ndarray, ix: np.ndarray, whole_target: bool = False) -> np.ndarray:
    """The distance in pixels from each pixel (IY, IX) to the nearest True pixel of TARGET, found on a window around the
    pixels (with every pixel of TARGET when WHOLE_TARGET) and on the whole array when a distance reaches the window's margin."""
    if not len(iy):
        return np.zeros(0, np.float32)
    h, w = target.shape
    y0, y1, x0, x1 = int(iy.min()), int(iy.max()), int(ix.min()), int(ix.max())
    if whole_target:
        ty, tx = np.flatnonzero(target.any(axis=1)), np.flatnonzero(target.any(axis=0))
        if len(ty):
            y0, y1, x0, x1 = min(y0, int(ty[0])), max(y1, int(ty[-1])), min(x0, int(tx[0])), max(x1, int(tx[-1]))
        margin = 1
    else:
        margin = DISTANCE_MARGIN_PX
    y0, y1, x0, x1 = max(y0 - margin, 0), min(y1 + margin + 1, h), max(x0 - margin, 0), min(x1 + margin + 1, w)
    d = _distance(~target[y0:y1, x0:x1])[iy - y0, ix - x0]
    if whole_target or not len(d) or float(d.max()) < margin or (y1 - y0, x1 - x0) == (h, w):
        return d
    return _distance(~target)[iy, ix]


def tissue_residual(cells_img: np.ndarray, tissue: TissueMask, *, radius_um: float | None = None) -> dict:
    """Outline distance (µm, 90th percentile) between the layer's occupied area and the H&E tissue area, both closed at
    the tissue setting's radius with every hole filled, counting only outline the layer could have covered: the tissue
    edge inside the layer's capture extent (the hull of its points, one spacing and a half beyond) and the layer's
    outline where it lies outside the tissue. A capture area smaller than the section puts the layer's outline inside
    the tissue; that part is the capture boundary and is not compared. `outline_used_share` is the share of the tissue
    edge that was compared; below OUTLINE_USED_MIN the check is inconclusive (`measured` false, `inconclusive` true).
    Also the share of the layer's points that fall on the tissue area and the layer's spacing. On porous tissue it is
    a check only."""
    if len(cells_img) < 20:
        return {"measured": False, "n_landmarks": int(len(cells_img)), "residual_p90_um": None}
    st = tissue.settings
    nn, _ = cKDTree(cells_img).query(cells_img, k=2)
    pitch = float(np.median(nn[:, 1]))
    if radius_um is None:
        radius_um = float(max(2.0 * pitch, 2 * tissue.um_per_px, st.close_um))
    r = radius_um / tissue.um_per_px
    pad = int(np.ceil(r)) + 2
    h, w = tissue.mask.shape
    occ = occupancy(cells_img + pad * tissue.um_per_px, (h + 2 * pad, w + 2 * pad), tissue.um_per_px, radius_um, st)
    ref = _drop_small(fill_holes(erode(dilate(np.pad(tissue.mask, pad), r), r)),
                      st.min_tissue_um2 / tissue.um_per_px ** 2)
    occ, ref = occ[pad:pad + h, pad:pad + w], ref[pad:pad + h, pad:pad + w]
    ij = np.floor(cells_img / tissue.um_per_px).astype(int)
    inside = (ij[:, 0] >= 0) & (ij[:, 0] < ref.shape[1]) & (ij[:, 1] >= 0) & (ij[:, 1] < ref.shape[0])
    on = np.zeros(len(ij), bool)
    on[inside] = ref[ij[inside, 1], ij[inside, 0]]
    a, b = _edge(ref), _edge(occ)
    if not a.any() or not b.any():
        return {"measured": False, "n_landmarks": 0, "residual_p90_um": None}
    ay, ax = np.nonzero(a)
    edge_um = (np.c_[ax, ay] + 0.5) * tissue.um_per_px
    sample = cells_img if len(cells_img) <= 20000 else cells_img[np.random.default_rng(0).choice(len(cells_img), 20000, replace=False)]
    reach = Delaunay(sample).find_simplex(edge_um) >= 0
    reach |= cKDTree(sample).query(edge_um)[0] <= OUTLINE_REACH_PITCHES * pitch
    used = float(reach.mean())
    by, bx = np.nonzero(b)
    outside_b = _distance_to(ref, by, bx) * tissue.um_per_px
    out = {"measured": False, "n_landmarks": int(b.sum() + reach.sum()), "residual_p90_um": None,
           "outline_used_share": round(used, 4), "outline_used_min": OUTLINE_USED_MIN, "inconclusive": True,
           "outside_p90_um": round(float(np.percentile(outside_b, 90)), 2),
           "occupancy_radius_um": round(radius_um, 2), "sets_tier": not st.porous,
           "share_on_tissue": round(float(on.mean()), 4), "layer_spacing_um": round(pitch, 2)}
    if used < OUTLINE_USED_MIN:
        return out
    db = _distance_to(b, ay[reach], ax[reach], whole_target=True) * tissue.um_per_px
    d = np.concatenate([outside_b, db])
    return {**out, "measured": True, "inconclusive": False, "n_landmarks": int(len(d)),
            "residual_p90_um": round(float(np.percentile(d, 90)), 2)}


def layer_on_tissue(tissue_check: dict, settings, tissue: TissueMask) -> dict:
    """Whether the layer's own footprint agrees with the H&E tissue: at least SHARE_ON_TISSUE_MIN of its points on tissue
    (sets the tier); the layer's outline no farther outside the tissue than the layer's spacing, at least the tissue limit,
    is reported as `outline_ok` and sets no tier: on real Visium sections it did not separate placed-right from displaced."""
    if not tissue_check or tissue_check.get("share_on_tissue") is None:
        return {"measured": False, "ok": False}
    limit = max(tissue_check["layer_spacing_um"], float(settings.tissue_residual_um), 2 * tissue.um_per_px)
    ok = tissue_check["share_on_tissue"] >= SHARE_ON_TISSUE_MIN
    return {"measured": True, "ok": bool(ok), "outline_ok": bool(tissue_check["outside_p90_um"] <= limit),
            "share_on_tissue": tissue_check["share_on_tissue"],
            "outline_p90_um": tissue_check["outside_p90_um"], "outline_limit_um": round(limit, 2),
            "share_on_tissue_min": SHARE_ON_TISSUE_MIN}


def tier(pairing: str, unit: str, nucleus: dict | None, tissue: dict | None, settings,
         cells: dict | None = None) -> str | None:
    """NUCLEUS: the nucleus-centroid measurement; CELLS: the cell-centroid one (tissue level at best); TISSUE: the outline
    check, which sets a tier only where the tissue is not porous. A measurement sets a tier only when it covers the
    section (`covered_share`) and enough of what it covers is within the limit (`passed_share`)."""
    if unit == "regions":
        return "region_level"
    if unit == "bulk" or pairing in ("same_block", "same_subject"):
        return None
    _, _, _, pass_min = _shares(settings)
    for m in (nucleus, cells):
        if m and m.get("measured"):
            if pairing == "same_section" and m.get("method") == "nucleus centroids" and not m.get("censored") \
                    and m["passed_share_nucleus_level"] >= pass_min:
                return "nucleus_verified"
            if m["passed_share_tissue_level"] >= pass_min:
                return "tissue_verified"
            return "pending"
    if tissue and tissue.get("measured") and tissue.get("sets_tier") \
            and tissue["residual_p90_um"] <= settings.tissue_residual_um:
        return "tissue_verified"
    return "pending"


def _unread_cause(m: dict) -> str:
    n, inc = m.get("n_inconclusive") or 0, m.get("n_ambiguous") or 0
    tried = m.get("neighbour_test") or {}
    if not n and not inc:
        return ""
    parts = [f"{n} of {m.get('n_windows', 0)} windows could not be read against the image"]
    if inc:
        parts.append(f"{inc} of them had two offsets that agree equally well")
    if tried.get("untested"):
        parts.append(f"{tried['untested']} suspect or unread windows were left untested because fewer than {NEIGHBOUR_MIN} "
                     f"clean windows lie within {NEIGHBOUR_RADIUS_UM:g} um to give an offset to try")
    return " (" + "; ".join(parts) + ")"


def pending_reason(m: dict, settings) -> str | None:
    """One sentence naming each condition a window measurement failed, with its value and what it needs, the one furthest
    from its need first."""
    nuc_um, tis_um, cover_min, pass_min = _shares(settings)
    fails = []
    if not m.get("n_measurable"):
        return sentence(f"the covered share is 0.00 and the tier needs {cover_min:.2f}: no window of the layer holds enough "
                        f"landmarks to be measured")
    if m["covered_share"] < cover_min:
        fails.append(((cover_min - m["covered_share"]) / cover_min,
                      "the covered share is {} and the tier needs {}".format(*shown(m["covered_share"], cover_min))
                      + _unread_cause(m)))
    if m.get("largest_unread_share") is not None and m["largest_unread_share"] > _unread_max(settings):
        fails.append(((m["largest_unread_share"] - _unread_max(settings)) / _unread_max(settings),
                      f"the largest connected region of unread windows is {m['largest_unread_share']:.3f} of the section "
                      f"and the tier allows {_unread_max(settings):.3f}"))
    cap = m.get("capture")
    if cap and not cap["whole_capture"]:
        lost = [f for f in cap["fragments"] if not f["placed"]]
        fails.append((1.0, f"the layer's capture has {cap['n_major_fragments']} fragments and {len(lost)} of them "
                           f"({', '.join(str(f['points']) + ' landmarks' for f in lost)}) hold no tissue read against the image"))
    if m["n_measured"] < MIN_WINDOWS:
        fails.append((1.0, f"{m['n_measured']} windows were measured and the tier needs {MIN_WINDOWS}"))
    elif m.get("n_measured_pools", MIN_WINDOWS) < MIN_WINDOWS or m.get("n_measured_blocks", MIN_BLOCKS) < MIN_BLOCKS:
        fails.append((1.0, f"the {m['n_measured']} measured windows come from {m['n_measured_pools']} independent offsets in "
                           f"{m['n_measured_blocks']} blocks and the tier needs {MIN_WINDOWS} offsets in {MIN_BLOCKS} blocks"))
    elif m["passed_share_tissue_level"] < pass_min:
        fails.append(((pass_min - m["passed_share_tissue_level"]) / pass_min,
                      "the passed share is {} and the tissue level needs {}".format(*shown(m["passed_share_tissue_level"], pass_min))))
    if not fails:
        return None
    return sentence(*(t for _, t in sorted(fails, key=lambda f: -f[0])))


def _reason(nucleus: dict | None, cells: dict | None, settings, tr: str | None) -> str | None:
    if tr not in ("pending", None):
        return None
    for m in (nucleus, cells):
        if m and m.get("n_windows"):
            r = pending_reason(m, settings)
            if r:
                return r
    for m in (nucleus, cells):
        if m and m.get("reason"):
            return m["reason"]
    if tr == "pending":
        return sentence("no window of the layer could be read against the H&E image, so no tier is given")
    return None


def _said(m: dict | None) -> str:
    if not m or not m.get("measured"):
        return "Nothing was measured."
    return sentence(f"the layer's landmarks sit within {m['registration_error_um']['p90']:g} um of the H&E nuclei in 90 percent of "
            f"{m['n_measured']} measured windows, {m['covered_share']:.0%} of the windows with enough landmarks")


MEASURE_CACHE_MAX = 6
_MEASURES: dict = {}
_MEASURES_LOCK = threading.Lock()


def _digest(a) -> str | None:
    if a is None:
        return None
    a = np.ascontiguousarray(a, dtype=float)
    return hashlib.blake2b(a.tobytes(), digest_size=16, key=str(a.shape).encode()).hexdigest()


def measure(pyr: Pyramid | None, cells_img: np.ndarray, nuclei_img: np.ndarray | None, tissue: TissueMask, *,
            pairing: str, unit: str, settings, seed: int = 0, part: int | None = None, outline: bool = True,
            windows="all", settle: bool = False, keep_records: bool = False, cell_layer: bool = False) -> dict:
    wkey = windows if isinstance(windows, str) else tuple(map(tuple, np.asarray(windows).tolist()))
    key = (id(pyr), id(tissue), _digest(cells_img), _digest(nuclei_img), pairing, unit, repr(settings), seed, part, outline,
           wkey, settle, keep_records, cell_layer)
    with _MEASURES_LOCK:
        hit = _MEASURES.get(key)
    if hit is not None:
        cost.add("measure_cache_hit", 0.0)
        return copy.deepcopy(hit[0])
    out = _measure(pyr, cells_img, nuclei_img, tissue, pairing=pairing, unit=unit, settings=settings, seed=seed, part=part,
                   outline=outline, windows=windows, settle=settle, keep_records=keep_records, cell_layer=cell_layer)
    with _MEASURES_LOCK:
        if len(_MEASURES) >= MEASURE_CACHE_MAX:
            _MEASURES.pop(next(iter(_MEASURES)))
        _MEASURES[key] = (copy.deepcopy(out), pyr, tissue)
    return out


def _measure(pyr: Pyramid | None, cells_img: np.ndarray, nuclei_img: np.ndarray | None, tissue: TissueMask, *,
            pairing: str, unit: str, settings, seed: int = 0, part: int | None = None, outline: bool = True,
            windows="all", settle: bool = False, keep_records: bool = False, cell_layer: bool = False) -> dict:
    """The residual check of one transform on WINDOWS (default every in-tissue window of PART; None is every window): nucleus
    landmarks, cell centroids (only where no nucleus block is measured, or with CELL_LAYER) and (with OUTLINE) the tissue outline, and the tier they give. With SETTLE the
    registration error gets a block bootstrap interval, a nucleus tier whose interval reaches past the nucleus bar
    becomes tissue_verified, flagged marginal, the detector-free cross-check and the 200 um comparison are read, and
    the per-window records are kept under "records" for paired comparisons (KEEP_RECORDS keeps them without the
    rest)."""
    keep = settle or keep_records
    nuc = cel = None
    if pyr is not None and unit == "cells" and pairing == "same_section":
        if nuclei_img is not None and len(nuclei_img):
            nuc = nucleus_residual(pyr, nuclei_img, tissue, seed=seed, nuclei=True, part=part, windows=windows,
                                   keep_records=keep, settings=settings, settle=settle, comparison=settle)
        if cell_layer or nuc is None or not nuc.get("measured"):
            cel = nucleus_residual(pyr, cells_img, tissue, seed=seed, part=part, windows=windows, keep_records=keep,
                                   settings=settings, settle=settle)
    tis = tissue_residual(cells_img, tissue) if outline else None
    tr = tier(pairing, unit, nuc, tis, settings, cells=cel)
    use = next((x for x in (nuc, cel) if x and x.get("measured")), tis or {})
    out = {"tier": tr, "residual_p90_um": use.get("residual_p90_um"), "n_landmarks": use.get("n_landmarks", 0),
           "landmarks": use.get("method", "tissue outline"), "censored": use.get("censored"),
           "nucleus": nuc, "cells": cel, "tissue": tis}
    if keep:
        out["records"] = {"nucleus": nuc.pop("_records") if nuc else None,
                          "cells": cel.pop("_records") if cel else None}
    if settle:
        _settle(out, settings, seed)
        if nuc and nuc.get("measured") and pyr is not None:
            out["cross_check"] = _cross_check(pyr, nuclei_img, tissue, nuc, part, windows, seed)
    out["measurement"] = _measurement(out, nuc, cel, settings, part)
    return out


def _cross_check(pyr, nuclei_img, tissue, nuc: dict, part, windows, seed: int) -> dict:
    wins = tissue_windows(tissue, part) if isinstance(windows, str) else list(windows)
    cc = cross_check(pyr, nuclei_img, wins, seed)
    if cc["measured"]:
        gap = float(np.hypot(*(np.asarray(cc["peak_offset_um"]) - np.asarray(nuc["shift_um"]))))
        cc |= {"matched_offset_um": nuc["shift_um"], "gap_um": round(gap, 3), "tolerance_um": CROSS_CHECK_TOLERANCE_UM,
               "agrees": bool(gap <= CROSS_CHECK_TOLERANCE_UM)}
    return cc


def _measurement(out: dict, nuc: dict | None, cel: dict | None, settings, part) -> dict:
    nuc_um, tis_um, cover_min, pass_min = _shares(settings)
    m = next((x for x in (nuc, cel) if x and x.get("measured")), None) or nuc or cel
    res = {"windows": PART_NAMES.get(part, "listed"), "route": (m or {}).get("method"),
           "limits_um": {"nucleus_level": nuc_um, "tissue_level": tis_um},
           "needs": {"covered_share": cover_min, "passed_share": pass_min, "largest_unread_share_max": _unread_max(settings)}}
    if m:
        res |= {"n_windows": m["n_windows"], "n_measurable": m["n_measurable"], "n_measured": m["n_measured"],
                "n_inconclusive": m["n_inconclusive"], "n_ambiguous": m["n_ambiguous"],
                "n_resolved_by_neighbours": m["n_resolved_by_neighbours"], "neighbour_test": m["neighbour_test"],
                "covered_share": m["covered_share"], "inconclusive_share": m["inconclusive_share"],
                "largest_unread_share": m.get("largest_unread_share"),
                "passed_share": {"nucleus_level": m["passed_share_nucleus_level"],
                                 "tissue_level": m["passed_share_tissue_level"]}}
    if m and m.get("measured"):
        res["registration_error_um"] = {**m["registration_error_um"], "p90_interval": m.get("p90_interval_um"),
                                        "median_interval": m.get("median_interval_um")}
        res["scatter"] = {"median_um": m["scatter_median_um"], "p90_um": m["scatter_p90_um"],
                          "matched_share": m["matched_share"], "includes": "detector noise; never sets a tier"}
        if m.get("comparison"):
            res["comparison"] = m["comparison"]
    if m and m.get("window_map") is not None:
        res["window_map"] = m["window_map"]
    if out.get("cross_check"):
        res["cross_check"] = out["cross_check"]
        if out["cross_check"].get("measured") and not out["cross_check"].get("agrees"):
            res["flags"] = ["cross_check_disagrees"]
    res["reason"] = _reason(nuc, cel, settings, out["tier"])
    res["verified"] = _said(m)
    res["not_verified"] = "Detector noise and a bias shared by both detectors are not separated from registration error."
    return res


def _evidence(r: dict) -> str | None:
    recs = r.get("records") or {}
    for k in ("nucleus", "cells"):
        if r.get(k) and r[k].get("measured") and (not recs or recs.get(k) is not None):
            return k
    for k in ("nucleus", "cells"):
        if recs.get(k) is not None or (not recs and r.get(k)):
            return k
    return None


def _kind(r: dict) -> str | None:
    return _evidence(r)


def _settle(r: dict, settings, seed: int) -> None:
    kind = _kind(r)
    r["marginal"] = False
    if kind is None:
        return
    blk, recs = r[kind], r["records"][kind]
    boot = recs.get("boot")
    if boot is None or len(boot) == 0:
        return
    finite = boot[np.isfinite(boot)]
    iv = blk.get("p90_interval_um") or [float("inf"), float("inf")]
    r["uncertainty"] = {"landmarks": kind, "windows": int(len(recs["state"])), "resamples": int(len(boot)),
                        "level": BOOT_LEVEL, "block_windows": 4,
                        "p90_interval_um": [None if not np.isfinite(v) else round(float(v), 2) for v in iv],
                        "p90_se_um": round(float(finite.std()), 2) if len(finite) > 1 else None,
                        "measured_share": blk["covered_share"],
                        "nucleus_bar_share": round(float((boot <= settings.nucleus_residual_um).mean()), 3)}
    if r["tier"] == "nucleus_verified" and order_quantile(boot, BOOT_LEVEL) > settings.nucleus_residual_um:
        r["tier"], r["marginal"] = "tissue_verified", True


def strip(r: dict) -> dict:
    return {k: v for k, v in r.items() if k != "records"}


def flexibility(name: str) -> int:
    """How many degrees of freedom a candidate may use: 0 a translation, 1 a similarity (a mirror, quarter turn or
    pixel-size change included), 2 an affine, 3 a warp; the highest among the parts of its name."""
    level = 0
    for part in name.split("+"):
        if part == "warp":
            level = max(level, FLEXIBILITY["warp"])
        elif part == "affine" or part.endswith(".affine"):
            level = max(level, FLEXIBILITY["affine"])
        elif part.endswith(".similarity"):
            level = max(level, FLEXIBILITY["similarity"])
        elif "@" in part:
            orientation, scale = part.split("@", 1)
            if orientation != "identity" or float(scale) != 1.0:
                level = max(level, FLEXIBILITY["similarity"])
    return level


def improvement(start: dict, candidate: dict, seed: int, common: bool = False, rivals: int = 1) -> dict:
    """Paired block bootstrap over the same windows: how much lower the candidate's observed 90th percentile of window
    offsets is than the start's (a window failed or not measurable counts as beyond every limit); `lower_um` is the
    BOOT_LEVEL one-sided bound."""
    kind = _kind(candidate)
    if kind is None or _kind(start) != kind:
        return {"lower_um": None, "share_better": 0.0, "infinite": False}
    return paired_gain(start["records"][kind], candidate["records"][kind], seed, common=common, rivals=rivals)


def _block(r: dict) -> dict:
    k = _evidence(r)
    return r[k] if k else {}


def _share_triplet(r: dict) -> tuple:
    b = _block(r)
    return b.get("covered_share") or 0.0, b.get("passed_share_nucleus_level") or 0.0, \
        b.get("passed_share_tissue_level") or 0.0


def keep_decision(start: dict, candidate: dict, seed: int, rivals: int = 1) -> tuple[bool, dict, bool]:
    """Keep a candidate that reaches a higher tier than the start on the select windows, whatever the shares; otherwise
    when its error is lower than the start's by a margin whose bootstrap lower bound is above zero and it does not lower
    the covered share or the passed share at either limit. When either leaves more than UNREAD_COMPARE_MAX of its
    measurable windows unread, the gain is taken over the windows both read, so a placement that reads more windows
    gains nothing by it."""
    unread = max(_block(start).get("inconclusive_share") or 0.0, _block(candidate).get("inconclusive_share") or 0.0)
    gain = improvement(start, candidate, seed, common=unread > UNREAD_COMPARE_MAX, rivals=rivals)
    steady = all(c >= s - 1e-9 for c, s in zip(_share_triplet(candidate), _share_triplet(start)))
    lower = gain["lower_um"] is not None and gain["lower_um"] > 0
    higher = RANK.get(candidate.get("tier"), 0) > RANK.get(start.get("tier"), 0)
    return bool(higher or ((gain["infinite"] or lower) and steady)), gain, steady


def union_decision(start: dict, candidate: dict, seed: int, rivals: int = 1) -> tuple[bool, dict]:
    """Whether the candidate is measurably better than the start over the windows either one reads (`offsets.union_gain`:
    a window a placement does not read counts at the search range) and not measurably worse on the windows both read.
    `keep_decision` compares only common windows, so a start that is right where it reads and unread elsewhere looks
    equal to a candidate that is right everywhere."""
    kind = _kind(candidate)
    if kind is None or _kind(start) != kind:
        return False, {}
    gain = union_gain(start["records"][kind], candidate["records"][kind], seed, rivals=rivals)
    better = gain["lower_um"] is not None and gain["lower_um"] > 0
    not_worse = gain["common_upper_um"] is None or gain["common_upper_um"] >= 0
    return bool(better and not_worse), gain


def _eligible(r: dict) -> bool:
    b = _block(r)
    return (b.get("passed_share_tissue_level") or 0.0) >= PASSED_SHARE_MIN and (b.get("covered_share") or 0.0) >= RANK_COVERED_MIN


def _score(r: dict) -> tuple:
    b = _block(r)
    observed = b.get("observed_p90_um")
    return RANK.get(r["tier"], 0), int(_eligible(r)), -(1e9 if observed is None else observed)


def _covered(r: dict) -> float:
    return _block(r).get("covered_share") or 0.0


def _order_of(t: dict) -> tuple:
    return t["flexibility"], tuple(-v for v in t["score"])


ROOT_TIE_SHARE = 0.9
ROOT_MIN_SHARE = 1 / 3


def root_of(name: str) -> str:
    return name.split("+")[0]


def _windows_read(r: dict) -> float:
    b = _block(r)
    n = b.get("n_measured")
    return float(n) if n is not None else _covered(r) * float(b.get("n_windows") or 32)


def _observed(r: dict) -> float:
    v = _block(r).get("observed_p90_um")
    return 1e9 if v is None else float(v)


def _reads(r: dict) -> dict:
    v = _observed(r)
    return {"covered_share": round(float(_covered(r)), 4), "observed_p90_um": None if v >= 1e9 else round(v, 2)}


def _best_fit(selects: list) -> dict | None:
    fits = [r for r in selects if _observed(r) < 1e9]
    return min(fits, key=_observed) if fits else None


def _no_fit(selects: list, limit_um: float) -> dict | None:
    best = _best_fit(selects)
    if best is None or _observed(best) <= limit_um:
        return None
    return _reads(best)


def _within_root(tried: list, selects: list, pool: list, seed: int, limit_um: float | None = None) -> int:
    order = sorted(pool, key=lambda i: _order_of(tried[i]))
    current = order[0]
    rivals = [i for i in order[1:] if not (limit_um is not None and tried[i].get("warp_moves_um") is not None
                                           and tried[i]["warp_moves_um"] < limit_um)]
    for i in rivals:
        lower = improvement(selects[current], selects[i], seed, common=True, rivals=len(rivals))["lower_um"]
        if _covered(selects[i]) - _covered(selects[current]) >= READ_MIN or (lower is not None and lower > 0):
            current = i
    return current


def choose_candidate_why(tried: list, selects: list, pool: list, seed: int, limit_um: float | None = None) -> tuple[int | None, str | None]:
    """The index in POOL of the candidate to keep and the rule that chose it. Every candidate has a root, the unrefined
    placement it was refined from; parsimony (translation, similarity, affine, warp, a more flexible candidate replacing a
    simpler one only when the lower bound of the paired bootstrap of the select-window error gain on windows both read is
    above zero, or when it reads at least READ_MIN more of the windows) is applied only between refinements of one root.
    When some candidate has a tier the order is unchanged: tier first. When none has, a root stands for its best member
    (windows read, then lower observed 90th percentile) and is eligible when it reads at least max(MIN_WINDOWS, a third of
    the most any root reads); the eligible roots within ROOT_TIE_SHARE of the most windows read are tied on reading and the
    lowest observed 90th percentile wins; when no root is eligible, the simplest candidate from the start."""
    if not pool:
        return None, None
    if any(tried[i]["tier"] != "pending" for i in pool):
        return _within_root_all(tried, selects, pool, seed), "the best tier, then the simplest refinement not measurably worse"
    roots = {}
    for i in pool:
        roots.setdefault(root_of(tried[i]["candidate"]), []).append(i)
    stand = {r: max(m, key=lambda i: (_windows_read(selects[i]), -_observed(selects[i]))) for r, m in roots.items()}
    reads = {r: _windows_read(selects[i]) for r, i in stand.items()}
    top = max(reads.values())
    floor = min(MIN_WINDOWS, max(float(_block(selects[i]).get("n_measurable") or MIN_WINDOWS) for i in stand.values()))
    eligible = [r for r in roots if reads[r] >= max(floor, ROOT_MIN_SHARE * top)]
    if not eligible or top < floor:
        return _simplest_from_start(tried, selects, pool), "the simplest candidate from the start, because no placement read enough windows"
    tied = [r for r in eligible if reads[r] >= ROOT_TIE_SHARE * top]
    if len(tied) == 1:
        winner, why = tied[0], "read the most windows"
    else:
        winner = min(tied, key=lambda r: (_observed(selects[stand[r]]), min(tried[i]["flexibility"] for i in roots[r]), r))
        why = "lowest error among those that read as many windows"
    chosen = _within_root(tried, selects, roots[winner], seed, limit_um)
    if len(roots[winner]) > 1 and chosen != stand[winner]:
        why += "; within that placement the simplest refinement not measurably worse"
    return chosen, why


def _simplest_from_start(tried: list, selects: list, pool: list) -> int:
    return min([i for i in pool if tried[i]["candidate"].startswith("start+")] or pool, key=lambda i: _order_of(tried[i]))


def _within_root_all(tried: list, selects: list, pool: list, seed: int) -> int:
    if max(_covered(selects[i]) for i in pool) < READ_MIN:
        return _simplest_from_start(tried, selects, pool)
    return _within_root(tried, selects, pool, seed)


def choose_candidate(tried: list, selects: list, pool: list, seed: int, limit_um: float | None = None) -> int | None:
    return choose_candidate_why(tried, selects, pool, seed, limit_um)[0]


def _brief(t: dict) -> dict:
    tr = t["transform"]
    if tr.get("warp"):
        tr = {**tr, "warp": {k: v for k, v in tr["warp"].items() if k not in ("controls", "shifts", "support")}}
    return {**t, "transform": tr}


def coarse_keep(coarse: list) -> tuple[list, dict]:
    """The coarse candidates to seed from: every one whose overlap is within COARSE_TIE_RATIO of the best (at least
    COARSE_MIN_KEEP, at most COARSE_KEEP), and how ambiguous the orientation is."""
    if not coarse:
        return [], {"ratio_second_to_best": None, "tie_ratio": COARSE_TIE_RATIO, "tied": 0, "kept": 0, "considered": 0}
    top = coarse[0]["coarse_iou"]
    tied = [c for c in coarse if c["coarse_iou"] >= COARSE_TIE_RATIO * top]
    kept = coarse[:min(COARSE_KEEP, max(COARSE_MIN_KEEP, len(tied)))]
    second = coarse[1]["coarse_iou"] / top if len(coarse) > 1 and top > 0 else 0.0
    return kept, {"ratio_second_to_best": round(float(second), 4), "tie_ratio": COARSE_TIE_RATIO, "tied": len(tied),
                  "kept": len(kept), "considered": len(coarse)}


def search(pyr: Pyramid, tissue: TissueMask, layer_xy: np.ndarray, nuclei_xy: np.ndarray | None, start,
           start_tier: str, *, settings, pairing: str = "same_section", unit: str = "cells", seed: int = 0,
           scales=(1.0,), extra_seeds=(), start_supplied: bool = False, report: bool = True,
           allow_warp: bool = True) -> dict:
    """Candidate transforms for a section whose START (a record) did not reach nucleus_verified: mirrors and quarter
    turns (every orientation whose overlap is within COARSE_TIE_RATIO of the best is kept), a coarse translation and
    pixel-size scales (by footprint overlap), then a local translation and affine from window shifts of the
    landmarks, a translation from the detector-free haematoxylin profile (`cross_check`, reach PROFILE_REACH_UM), and last a smooth thin-plate warp through dense window shifts. Three disjoint sets of windows are
    used: candidates are FITTED on the FIT windows (the landmark checks only; the outline never promotes a candidate);
    they are RANKED, and the best one kept or dropped against START, on the SELECT windows (kept when its error is
    lower by a margin whose bootstrap lower bound is above zero and it lowers neither the covered nor the passed
    share, whether or not the tier changes); and the number that is published is measured on the REPORT windows alone.
    A candidate equal to START is never kept. START_TIER only says whether the section was searched, and is read on the SELECT
    windows. With REPORT false no REPORT window is read: a kept result carries the transform and a `finish` function that
    writes what the REPORT measurement of the final record changes in the text."""
    land = nuclei_xy if nuclei_xy is not None and len(nuclei_xy) else layer_xy
    start = record_of(start)

    def run(rec, part, settle=False, keep=False):
        with cost.stage("report_measure" if part == REPORT else "select_measures"):
            return measure(pyr, apply(rec, layer_xy), None if nuclei_xy is None else apply(rec, nuclei_xy), tissue,
                           pairing=pairing, unit=unit, settings=settings, seed=seed, part=part, outline=False,
                           settle=settle, keep_records=keep)

    def record(name, family, rec, rows, r):
        b = _block(r)
        tried.append({"candidate": name, "family": family, "transform": record_of(rec),
                      "windows_valid": int((rows[:, 4] >= SHIFT_Z).sum()) if len(rows) else 0,
                      "flexibility": flexibility(name), "tier": r["tier"], "residual_p90_um": r["residual_p90_um"],
                      "covered_share": b.get("covered_share"), "observed_p90_um": b.get("observed_p90_um"),
                      "score": list(_score(r)),
                      "warp_moves_um": ((rec.get("warp") or {}).get("fitted") or {}).get("max_displacement_um")})
        selects.append(r)

    coarse = coarse_candidates(layer_xy, tissue, start, scales)
    kept_coarse, ambiguity = coarse_keep(coarse)
    seeds = [("start", "start", start), *extra_seeds]
    base = base_matrix(start)
    for c in kept_coarse:
        t = np.asarray(c["transform"]["matrix"])
        same = c["name"] == "identity@1" and np.hypot(*(t[:2, 2] - base[:2, 2])) < REFINE_SEARCH_UM / 2
        if not same:
            seeds.append((c["name"], c["family"], c["transform"]))
    budget = MAX_MEASURED + len(extra_seeds) + 2 * max(0, len(kept_coarse) - COARSE_MIN_KEEP)
    tried, selects, measured = [], [], 0
    for name, family, rec in seeds:
        with cost.stage("window_shifts"):
            rows = window_shifts(pyr, apply(rec, land), tissue, seed=seed, part=FIT)
        variants = [(f"{name}+{k}", "refinement", frames.compose(d, rec)) for k, d in refinements(rows)] or \
            ([] if name == "start" else [(name, family, rec)])
        if (name, family, rec) in list(extra_seeds):
            variants = [(name, family, rec), *variants]
        profile = cross_check(pyr, apply(rec, land), tissue_windows(tissue, FIT), seed, reach_um=PROFILE_REACH_UM)
        if profile["measured"]:
            d = np.eye(3)
            d[:2, 2] = profile["peak_offset_um"]
            variants.append((f"{name}+profile_translation", "refinement", frames.compose(d, rec)))
            budget += 1
        for vname, vfamily, vrec in variants:
            if measured >= budget:
                break
            measured += 1
            record(vname, vfamily, vrec, rows, run(vrec, SELECT, keep=True))
            if tried[-1]["tier"] == "nucleus_verified":
                break
        if tried and tried[-1]["tier"] == "nucleus_verified":
            break
    if not any(t["tier"] == "nucleus_verified" for t in tried):
        pick = choose_candidate(tried, selects, list(range(len(tried))), seed, settings.nucleus_residual_um)
        top = None if pick is None else tried[pick]
        base_name, base_rec = (top["candidate"], top["transform"]) if top else ("start", start)
        if allow_warp and not record_of(base_rec).get("warp") and (pick is None or _covered(selects[pick]) >= READ_MIN):
            with cost.stage("warp"):
                rows = window_shifts(pyr, apply(base_rec, land), tissue, seed=seed, part=FIT, search_um=WARP_SEARCH_UM,
                                     n=WARP_WINDOWS)
                warp = warp_candidate(rows, seed)
            if warp is not None:
                warp["support"] = warp_support(tissue)
                rec = {"base_matrix": base_matrix(base_rec).tolist(), "warp": warp}
                warp["fitted"].update(warp_effect(rec, land))
                record(f"{base_name}+warp", "warp", rec, rows, run(rec, SELECT, keep=True))
    out = {"start_tier": start_tier, "coarse": [{k: c[k] for k in ("name", "family", "coarse_iou", "coarse_um")}
                                                for c in coarse],
           "orientation_ambiguity": ambiguity, "candidates": [_brief(t) for t in tried],
           "windows": {"fit": "candidates fitted", "select": "candidates ranked, kept or dropped", "report": "published"},
           "chosen": None, "kept": False, "select": None}
    pick, rule = choose_candidate_why(tried, selects, list(range(len(tried))), seed, settings.nucleus_residual_um)
    if pick is None:
        return out
    n_rivals = max(1, sum(1 for t in tried if record_of(t["transform"]) != start))
    best = tried[pick] if tried[pick]["tier"] != "pending" else None
    if best is None:
        pick, rule = choose_candidate_why(tried, selects, [i for i, t in enumerate(tried) if record_of(t["transform"]) != start], seed,
                                          settings.nucleus_residual_um)
        if pick is None or RANK.get(start_tier, 0) > 0:
            return out
        top = tried[pick]
        aside = None
        who = "supplied" if start_supplied else "start"
        before = run(start, SELECT, settle=True)
        independent = [i for i, t in enumerate(tried)
                       if not t["candidate"].startswith("start+") and record_of(t["transform"]) != start]
        alt = choose_candidate(tried, selects, independent, seed, settings.nucleus_residual_um) if independent else None
        rivals = [top] + ([tried[alt]] if alt is not None and tried[alt] is not top else [])
        keep, gain, steady, union = False, None, None, None
        for rival in rivals:
            chosen = run(rival["transform"], SELECT, settle=True)
            read_start, read_rival = _covered(before), _covered(chosen)
            note = {"candidate": rival["candidate"], f"reads_{who}": read_start, "reads_candidate": read_rival}
            if read_rival > 0 and read_start < read_rival * READ_MIN:
                aside = {**note, "cause": "it reads fewer than a third of the windows the candidate reads"}
            else:
                keep, gain, steady = keep_decision(before, chosen, seed, rivals=n_rivals)
                if not keep:
                    won, union = union_decision(before, chosen, seed, rivals=n_rivals)
                    if won:
                        keep = True
                        aside = {**note, "cause": "the union comparison: over the windows either placement reads, the candidate is "
                                 "measurably better and not worse where both read", "union": union}
                if not keep and read_rival - read_start >= READ_MIN and read_rival >= START_RIVAL_COVERED_MIN:
                    aside = {**note, "cause": "the candidate reads at least a third more of the windows and most of the section"}
            if aside is not None or keep:
                top = rival
                break
        out.update(chosen=top["candidate"], improvement=gain, shares_not_lower=steady,
                   start_reads=_reads(before), proposal_reads=_reads(chosen))
        if union:
            out["union_comparison"] = union
        if aside is None and not keep:
            nothing = _no_fit(selects + [before, chosen], settings.tissue_residual_um)
            if nothing is not None:
                out["no_fit"] = sentence(f"no candidate fits this section: the best reads {nothing['covered_share']:.0%} of the windows "
                                         f"at {nothing['observed_p90_um']:g} um; the {who} frame stays, unverified")
                out["why_not"] = out["no_fit"]
            else:
                out["why_not"] = f"no candidate reached a tier and none is measurably better than the {who} frame, which stays"
            return out
        if aside is not None:
            out[f"{who}_set_aside"] = aside
        if "start_reads" not in out:
            at = next((i for i, t in enumerate(tried) if record_of(t["transform"]) == start), None)
            if at is not None:
                out.update(start_reads=_reads(selects[at]), proposal_reads=_reads(selects[next(i for i, t in enumerate(tried) if t is top)]))
        out.update(chosen=top["candidate"], kept=True, transform=top["transform"],
                   ranking=sorted(({"candidate": t["candidate"], "score": t["score"]} for t in tried),
                                  key=lambda x: tuple(x["score"]), reverse=True))

        def finish(result, top=top, rule=rule, aside=aside, who=who, selects=selects, tried=tried):
            if result["tier"] != "pending":
                return
            lead = ("no candidate reached a tier" if all(t["tier"] == "pending" for t in tried) else
                    "a more flexible candidate reached a tier on the select windows without lowering the error beyond "
                    "the bootstrap noise")
            if top["flexibility"] >= FLEXIBILITY["warp"]:
                rule = rule.split("; within that placement")[0].replace("the best tier, then the simplest refinement not measurably worse", "the best tier")
            said = f"{lead}; {top['candidate']} is proposed for review and is not verified ({rule})"
            nothing = _no_fit(selects, settings.tissue_residual_um) if all(t["tier"] == "pending" for t in tried) else None
            if nothing is not None:
                said = (f"no placement fits this section: the best candidate reads {nothing['covered_share']:.0%} of the windows at "
                        f"{nothing['observed_p90_um']:g} um (90th percentile), beyond the {settings.tissue_residual_um:g} um tissue limit; "
                        f"the placement kept is the lowest error found and is not verified")
                out["no_fit"] = sentence(said)
            out["choice_rule"] = rule
            if aside is not None:
                said = sentence(f"the {who} frame was set aside: it reads {aside[f'reads_{who}']:.0%} of the windows and "
                                f"{aside['candidate']} reads {aside['reads_candidate']:.0%} ({aside['cause']})", said)
            measurement = result.get("measurement") or {}
            measurement["reason"] = sentence(measurement.get("reason"), said)
            result["measurement"] = measurement
            out["proposed_unverified"] = True

        if report:
            published = strip(run(top["transform"], REPORT, settle=True))
            published["tissue"] = tissue_residual(apply(top["transform"], layer_xy), tissue)
            out["result"] = published
            finish(published)
        else:
            out["finish"] = finish
        return out
    if record_of(best["transform"]) == start:
        out.update(chosen=best["candidate"], why_not="the chosen candidate is the start frame")
        return out
    chosen = run(best["transform"], SELECT, settle=True)
    before = run(start, SELECT, settle=True)
    keep, gain, steady = keep_decision(before, chosen, seed, rivals=n_rivals)
    brief = ("tier", "residual_p90_um", "n_landmarks", "landmarks", "censored", "marginal", "uncertainty")
    out.update(chosen=best["candidate"], select={k: chosen.get(k) for k in brief},
               start_select={k: before.get(k) for k in brief}, improvement=gain, shares_not_lower=steady)
    if keep:
        out.update(kept=True, transform=best["transform"])
        if report:
            published = strip(run(best["transform"], REPORT, settle=True))
            published["tissue"] = tissue_residual(apply(best["transform"], layer_xy), tissue)
            out["result"] = published
    else:
        out["why_not"] = ("the error is not lower than the start frame's beyond the bootstrap noise of the select windows"
                          if steady else "the candidate lowers the covered or the passed share of the start frame")
    return out


def qc_image(pyr: Pyramid, tissue: TissueMask, before_img: np.ndarray, after_img: np.ndarray | None, path: Path, *,
             display: bool, max_points: int = 40000, seed: int = 0) -> Path:
    """Landmarks over the H&E thumbnail under the first transform (left) and the kept one (right). Without DISPLAY
    (the dataset's display policy) the background is the tissue mask, never the image."""
    extent = max(pyr.width, pyr.height) * pyr.um_per_px
    um = max(2.0, extent / 900)
    if display:
        bg = pyr.at_resolution(um)
    else:
        m = _resample(tissue.mask, tissue.um_per_px / um)
        bg = np.where(m[..., None], 205, 245).astype(np.uint8).repeat(3, axis=2)
    rng = np.random.default_rng(seed)
    panels = []
    for pts in (before_img, after_img if after_img is not None else before_img):
        if len(pts) > max_points:
            pts = pts[rng.choice(len(pts), max_points, replace=False)]
        p = np.floor(pts / um).astype(int)
        ok = (p[:, 0] >= 0) & (p[:, 0] < bg.shape[1]) & (p[:, 1] >= 0) & (p[:, 1] < bg.shape[0])
        panel = bg.copy()
        panel[p[ok, 1], p[ok, 0]] = (0, 190, 255)
        panels.append(panel)
    gap = np.full((bg.shape[0], 6, 3), 255, np.uint8)
    img = Image.fromarray(np.concatenate([panels[0], gap, panels[1]], axis=1))
    draw = ImageDraw.Draw(img)
    draw.text((6, 4), "first transform", fill=(0, 0, 0))
    draw.text((bg.shape[1] + 12, 4), "kept transform", fill=(0, 0, 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path
