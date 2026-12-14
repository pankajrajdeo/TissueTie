"""The keypoint residual: how far a transform leaves matched image points from each other, read on matches it was not
fitted to. Matches are split by the colour of the checkerboard window (the same windows as the nucleus check) they lie in;
every candidate is fitted on the fit colour and read on the other. A match counts as a true correspondence only when its
displacement agrees with the fit-colour matches around it, so wrong matches do not inflate the residual and a smooth
local deformation is not mistaken for wrong matches."""
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .transforms import apply_transform, base_matrix

from .offsets import BOOT_LEVEL, BOOTSTRAP, INTERVAL_TAIL, blocks_of, bound_tail, order_quantile, resample_blocks, sentence, shown
from .propose.geometry import occupancy
from .propose.image_features import RANSAC_PX, Matches
from .propose.nucleus_density import FIT, HELD_OUT, REPORT, SELECT, WINDOW_UM, in_part, set_name

RANK = {"pending": 0, "tissue_verified": 1, "nucleus_verified": 2}
MIN_KEYPOINTS = 30
MIN_WINDOWS = 3
COVERED_SHARE_MIN = 0.5
COVERED_CAUTION = 0.86
_TIER_RANK = {"pending": 0, "tissue_verified": 1, "nucleus_verified": 2}
PASSED_SHARE_MIN = 0.9
COVERED_SLACK = 0.03
RANK_COVERED_MIN = 0.5
COVER_RADIUS_UM = WINDOW_UM / 2
COVER_SAMPLE = 4000
COVER_NEIGHBOURS = 5
SCALE_FLAG = 0.01
SCALE_REFUSE = 0.05
FOOTPRINT_PITCH_FACTOR = 0.35
FOOTPRINT_RASTER_PX = 512
FOOTPRINT_MIN_RASTER_UM = 8.0
NEIGHBOURS = 6
REACH_UM = 4 * WINDOW_UM
GROW_ITERATIONS = 8
TOLERANCE_K = 3.0
NULL_DIRECTIONS = 8
NULL_STEP_TOLERANCES = 8
NULL_FACTOR = 1.5


@dataclass
class Consensus:
    fit: np.ndarray
    unseen: np.ndarray
    tolerance_um: float
    n_seed: int
    n_unseen_matches: int
    null_matches: float
    null_by_part: dict | None = None


def _local(tree: cKDTree, e_ref: np.ndarray, query: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Median displacement of the NEIGHBOURS nearest reference matches (within REACH_UM) of each query point, and
    whether it had any."""
    k = min(NEIGHBOURS, tree.n)
    d, idx = tree.query(query, k=k, distance_upper_bound=REACH_UM)
    d, idx = d.reshape(len(query), k), idx.reshape(len(query), k)
    out = np.zeros((len(query), 2))
    have = np.zeros(len(query), bool)
    for i in range(len(query)):
        near = idx[i][np.isfinite(d[i])]
        if len(near):
            out[i], have[i] = np.median(e_ref[near], axis=0), True
    return out, have


def consensus(matches: Matches, record: dict) -> Consensus | None:
    """The fit-colour matches that agree with RECORD (the best fit, a robust affine of the fit colour), grown over matches
    that agree with their neighbours' displacements, and the unseen-colour matches that agree with the fit ones."""
    colour = matches.colour
    e = matches.image_um - apply_transform(record, matches.layer_um)
    threshold = RANSAC_PX * matches.work_um
    seed = (colour == FIT) & (np.hypot(*e.T) <= threshold)
    if seed.sum() < MIN_KEYPOINTS:
        return None
    member = seed.copy()
    tol = threshold
    for _ in range(GROW_ITERATIONS):
        pos = np.flatnonzero(member)
        tree = cKDTree(matches.image_um[pos])
        med, have = _local(tree, e[pos], matches.image_um)
        dev = np.hypot(*(e - med).T)
        spread = float(np.median(dev[pos][have[pos]])) if have[pos].any() else 0.0
        tol = max(threshold, TOLERANCE_K * 1.4826 * spread)
        grown = member | ((colour == FIT) & have & (dev <= tol))
        if (grown == member).all():
            break
        member = grown
    pos = np.flatnonzero(member)
    tree = cKDTree(matches.image_um[pos])
    unseen_idx = np.flatnonzero(colour == HELD_OUT)
    unseen = np.zeros(len(colour), bool)
    null = 0.0
    null_by_part = {SELECT: 0.0, REPORT: 0.0}
    if len(unseen_idx):
        q = matches.image_um[unseen_idx]
        med, have = _local(tree, e[pos], q)
        dev = np.hypot(*(e[unseen_idx] - med).T)
        unseen[unseen_idx] = have & (dev <= tol)
        angles = np.arange(NULL_DIRECTIONS) * 2 * np.pi / NULL_DIRECTIONS
        step = NULL_STEP_TOLERANCES * tol
        inside = [have & (np.hypot(*(e[unseen_idx] + step * np.array([np.cos(a), np.sin(a)]) - med).T) <= tol) for a in angles]
        null = float(np.mean([float(x.sum()) for x in inside]))
        for part in (SELECT, REPORT):
            sub = part_mask(matches, part)[unseen_idx]
            null_by_part[part] = float(np.mean([float(x[sub].sum()) for x in inside]))
    return Consensus(member, unseen, float(tol), int(seed.sum()), int(len(unseen_idx)), null, null_by_part)


def residuals(record: dict, matches: Matches, mask: np.ndarray) -> np.ndarray:
    return np.hypot(*(apply_transform(record, matches.layer_um[mask]) - matches.image_um[mask]).T)


def part_mask(matches: Matches, part: int | None) -> np.ndarray:
    w = matches.window
    return in_part(w[:, 0], w[:, 1], part)


def implied_frame(record: dict, points: np.ndarray | None = None) -> dict:
    """The scale, anisotropy and turn (away from the nearest mirror or quarter turn) that RECORD's linear part implies
    between the layer's micrometres and the image's: both are in micrometres, so a correct frame has scale 1. For a
    record with a warp the linear part is that of the affine fitted to the whole map over POINTS, and only its scale is
    judged (the warp's own shear is a deformation, not a pixel size)."""
    warped = bool(dict.get(record, "warp"))
    if points is not None and len(points) >= 3 and warped:
        pts = np.asarray(points, float)
        design = np.c_[pts, np.ones(len(pts))]
        lin = np.linalg.lstsq(design, apply_transform(record, pts), rcond=None)[0][:2].T
    else:
        lin = np.asarray(base_matrix(record), float)[:2, :2]
    u, sv, vt = np.linalg.svd(lin)
    q = u @ vt
    turn = float(np.degrees(np.arctan2(q[1, 0], q[0, 0])))
    return {"scale": round(float(np.sqrt(abs(np.linalg.det(lin)))), 5), "anisotropy": round(float(sv[0] / sv[1]), 5),
            "turn_deg": round(((turn + 45.0) % 90.0) - 45.0, 3), "warped": warped}


def scale_verdict(frame: dict, confirmed: bool = False) -> dict:
    dev = abs(frame["scale"] - 1.0) if frame.get("warped") else max(abs(frame["scale"] - 1.0), frame["anisotropy"] - 1.0)
    flag = bool(round(dev, 4) > SCALE_FLAG)
    refused = bool(round(dev, 4) > SCALE_REFUSE and not confirmed)
    return {**frame, "flag": flag, "refused": refused, "confirmed": bool(confirmed),
            "flag_above": SCALE_FLAG, "refuse_above": SCALE_REFUSE}


def footprint_gap(layer: np.ndarray, other: np.ndarray, pitch: float, floor_um: float = 0.0) -> dict:
    """The 90th percentile of the distance from the outline of the area LAYER's points occupy to the area OTHER's points
    occupy (both closed at twice the layer's spacing, holes filled; 0 where the outline lies inside it), and its limit:
    half the layer's spacing, at least FLOOR_UM. One-sided: a layer may cover less than the matches do, never more."""
    from scipy import ndimage

    both = np.vstack([layer, other])
    um = max(float(max(both.max(axis=0) - both.min(axis=0))) / FOOTPRINT_RASTER_PX, FOOTPRINT_MIN_RASTER_UM)
    radius = max(2.0 * pitch, 2 * um)
    lo, hi = both.min(axis=0) - radius - um, both.max(axis=0) + radius + um
    shape = tuple(int(np.ceil(v / um)) + 2 for v in (hi - lo)[::-1])
    a, b = occupancy(layer - lo, shape, um, radius), occupancy(other - lo, shape, um, radius)
    ea, eb = a & ~ndimage.binary_erosion(a), b & ~ndimage.binary_erosion(b)
    if not ea.any() or not eb.any():
        return {"p90_um": None, "limit_um": None}
    d = (ndimage.distance_transform_edt(~b) * um)[ea]
    return {"p90_um": round(float(np.percentile(d, 90)), 2),
            "limit_um": round(float(max(FOOTPRINT_PITCH_FACTOR * pitch, floor_um, 2 * um)), 2)}


def _spacing(points: np.ndarray) -> float:
    return float(np.median(cKDTree(points).query(points, k=2)[0][:, 1])) if len(points) > 2 else 0.0


def layer_shares(record: dict, matches: Matches, unseen: np.ndarray, layer_points: np.ndarray, part: int | None,
                 limit_um: float) -> dict:
    """Of the layer's points in the windows of PART (found by RECORD): the share with consensus unseen matches within
    COVER_RADIUS_UM (covered: the points that were measured; the rest are inconclusive, they have no offset and no
    claim is made about them) and, over the covered points, the share whose matches' median residual is within
    LIMIT_UM (passed)."""
    pos = apply_transform(record, layer_points)
    w = np.floor(pos / WINDOW_UM).astype(int)
    pts = layer_points[in_part(w[:, 0], w[:, 1], part)]
    if len(pts) == 0:
        return {"covered_share": 0.0, "passed_share": 0.0, "inconclusive_share": 1.0, "n_layer_points": 0}
    has = np.zeros(len(pts), bool)
    passed = np.zeros(len(pts), bool)
    if unseen.any():
        r = residuals(record, matches, unseen)
        k = min(COVER_NEIGHBOURS, int(unseen.sum()))
        d, idx = cKDTree(matches.layer_um[unseen]).query(pts, k=k, distance_upper_bound=COVER_RADIUS_UM)
        d, idx = d.reshape(len(pts), k), idx.reshape(len(pts), k)
        for i in range(len(pts)):
            near = idx[i][np.isfinite(d[i])]
            has[i] = bool(len(near))
            passed[i] = bool(len(near) and np.median(r[near]) <= limit_um)
    covered = float(has.mean())
    return {"covered_share": round(covered, 4), "passed_share": round(float(passed.sum() / max(has.sum(), 1)), 4),
            "inconclusive_share": round(1.0 - covered, 4), "n_layer_points": int(len(pts))}


def read(record: dict, matches: Matches, cons: Consensus, *, limit_um: float, seed: int = 0,
         layer_points: np.ndarray | None = None, part: int | None = HELD_OUT, pixel_size_confirmed: bool = False,
         covered_min: float = COVERED_SHARE_MIN, passed_min: float = PASSED_SHARE_MIN) -> dict:
    """RECORD's residual on the unseen consensus matches of PART (HELD_OUT, SELECT or REPORT windows), the tier it gives
    and a block bootstrap interval of the 90th percentile over windows. With LAYER_POINTS the layer enters: the
    share of its points near any unseen match (covered_share) and near matches that agree with RECORD within the
    limit (passed_share, which must reach PASSED_SHARE_MIN), how far the outline of the layer lies outside the area
    the matches cover in the layer's own frame, and the scale RECORD implies, which is refused beyond SCALE_REFUSE unless
    the pixel size is confirmed. Without them the tier says only that the two images agree."""
    pm = part_mask(matches, part)
    unseen = cons.unseen & pm
    fit_res = residuals(record, matches, cons.fit)
    r = residuals(record, matches, unseen)
    windows = [tuple(w) for w in matches.window[unseen]]
    keys = sorted(set(windows))
    n = int(len(r))
    share = float(((matches.colour == HELD_OUT) & pm).sum() / max((matches.colour == HELD_OUT).sum(), 1))
    null = cons.null_by_part[part] if cons.null_by_part is not None and part in cons.null_by_part else cons.null_matches * share
    excess = n - null
    measured = bool(n >= MIN_KEYPOINTS and len(keys) >= MIN_WINDOWS and n >= NULL_FACTOR * null
                    and excess >= 3 * np.sqrt(null + 1))
    out = {"measured": measured, "n_unseen": n, "n_windows": len(keys), "n_fit": int(len(fit_res)),
           "fit_median_um": _r(np.median(fit_res)) if len(fit_res) else None,
           "fit_p90_um": _r(np.percentile(fit_res, 90)) if len(fit_res) else None,
           "unseen_median_um": _r(np.median(r)) if n else None, "unseen_p90_um": _r(np.percentile(r, 90)) if n else None,
           "tier": "pending", "marginal": False, "p90_interval_um": [None, None], "covered_share": None,
           "passed_share": None, "footprint": None, "scale": scale_verdict(implied_frame(record, matches.layer_um[cons.fit | cons.unseen][:4000]), pixel_size_confirmed),
           "reason": None, "cautions": []}
    listed = cons.fit | cons.unseen
    out["window_map"] = _window_map(record, matches, listed, [tuple(w) for w in matches.window[listed]], limit_um, layer_points, None)
    if layer_points is not None and len(layer_points):
        out |= layer_shares(record, matches, unseen, layer_points, part, limit_um)
        members = cons.fit | cons.unseen
        out["footprint"] = footprint_gap(layer_points, matches.layer_um[members], _spacing(layer_points), limit_um) \
            if members.sum() >= 3 else None
    if not measured:
        out["reason"] = sentence(f"Only {n} matches in {len(keys)} windows on tissue the fit did not see and the measurement needs "
                                 f"at least {MIN_KEYPOINTS} matches in {MIN_WINDOWS} windows standing above chance")
        return out
    groups = _by_block(r, windows, keys)
    out["_groups"] = groups
    picks = resample_blocks(len(groups), seed)
    boot = _boot(groups, picks)
    lo, hi = order_quantile(boot, INTERVAL_TAIL), order_quantile(boot, 1 - INTERVAL_TAIL)
    out["p90_interval_um"] = [_r(lo), _r(hi)]
    out["n_blocks"] = len(groups)
    why = []
    if out["unseen_p90_um"] > limit_um:
        why.append(((out["unseen_p90_um"] - limit_um) / limit_um,
                    f"the 90th percentile residual on matches the fit did not see is {out['unseen_p90_um']:g} um and the "
                    f"tissue level allows {limit_um:g} um"))
    if out["passed_share"] is not None:
        if out["covered_share"] < covered_min:
            why.append(((covered_min - out["covered_share"]) / covered_min,
                        "the covered share is {} and the tier needs {}".format(*shown(out["covered_share"], covered_min))))
        if out["covered_share"] < COVERED_CAUTION and out["covered_share"] >= covered_min:
            out["cautions"].append(sentence(f"The share of the layer checked by matches the fit did not see is {out['covered_share']:.3f} "
                                            f"(the simulated calibration refused below {COVERED_CAUTION}); a region the matches "
                                            f"do not reach can pass, and the share did not separate placed-right from displaced "
                                            f"sections on real Visium data, so it sets no tier above {covered_min:g}"))
        if out["passed_share"] < passed_min:
            why.append(((passed_min - out["passed_share"]) / passed_min,
                        "the passed share is {} and the tissue level needs {}".format(*shown(out["passed_share"], passed_min))))
        fp = out["footprint"]
        if fp and fp["p90_um"] is not None and fp["p90_um"] > fp["limit_um"]:
            out["cautions"].append(sentence(f"the layer's outline lies {fp['p90_um']:g} um outside the area the matches cover "
                                            f"in its own frame and the check allows {fp['limit_um']:g} um; the check did not "
                                            "separate placed-right from displaced sections on real Visium data and sets no tier"))
    if out["scale"]["refused"]:
        why.append((1.0, f"the frame implies scale {out['scale']['scale']:g}, more than {SCALE_REFUSE:.0%} from the "
                         "declared pixel sizes; check the pixel sizes and pass --pixel-size-confirmed to accept it"))
    why = [t for _, t in sorted(why, key=lambda x: -x[0])]
    out["reason"] = sentence(*why)
    if not why:
        out["tier"] = "tissue_verified"
        out["marginal"] = bool(hi > limit_um)
    return out


def _window_map(record: dict, matches: Matches, unseen: np.ndarray, windows: list, limit_um: float,
                layer_points: np.ndarray | None = None, part: int | None = None) -> list[dict]:
    out = []
    seen = set()
    if windows:
        off = matches.image_um[unseen] - apply_transform(record, matches.layer_um[unseen])
        keys = np.array(windows, int)
        for k in sorted(set(windows)):
            sel = (keys == k).all(axis=1)
            v = np.median(off[sel], axis=0)
            length = float(np.hypot(*v))
            seen.add((int(k[0]), int(k[1])))
            out.append({"x": int(k[0]), "y": int(k[1]), "size_um": WINDOW_UM, "state": "measured", "n_points": int(sel.sum()),
                        "offset_um": [round(float(a), 3) for a in v], "length_um": round(length, 3),
                        "passed_nucleus_level": False, "passed_tissue_level": bool(length <= limit_um),
                        "report": bool(in_part(k[0], k[1], REPORT)), "set": set_name(int(k[0]), int(k[1])), "pool": None, "resolved_by_neighbours": False,
                        "reason": None})
    if layer_points is not None and len(layer_points):
        w = np.floor(apply_transform(record, layer_points) / WINDOW_UM).astype(int)
        w = w[in_part(w[:, 0], w[:, 1], part)]
        cells, counts = np.unique(w, axis=0, return_counts=True)
        for k, c in zip(cells, counts):
            if (int(k[0]), int(k[1])) in seen:
                continue
            out.append({"x": int(k[0]), "y": int(k[1]), "size_um": WINDOW_UM, "state": "inconclusive", "n_points": int(c),
                        "offset_um": None, "length_um": None, "passed_nucleus_level": False, "passed_tissue_level": False,
                        "report": bool(in_part(k[0], k[1], REPORT)), "set": set_name(int(k[0]), int(k[1])), "pool": None, "resolved_by_neighbours": False,
                        "reason": "No matches the fit did not see near the layer's points in this window."})
    return out


def _r(v) -> float:
    return round(float(v), 3)


def _by_block(r: np.ndarray, windows: list, keys: list) -> list:
    block = blocks_of(np.array(keys, float) * WINDOW_UM)
    where = {k: b for k, b in zip(keys, block)}
    idx = np.array([where[w] for w in windows], int)
    return [r[idx == b] for b in range(int(block.max()) + 1)]


def _boot(groups: list, picks: np.ndarray) -> np.ndarray:
    out = np.full(len(picks), np.inf)
    for b, idx in enumerate(picks):
        pooled = np.concatenate([groups[i] for i in idx]) if len(idx) else np.zeros(0)
        if len(pooled):
            out[b] = np.percentile(pooled, 90)
    return out


def improvement(start: dict, candidate: dict, seed: int = 0, rivals: int = 1) -> dict:
    """Paired block bootstrap over the same unseen windows: how much lower the candidate's p90 is than START's; `lower_um`
    is the one-sided bound at `offsets.bound_tail(RIVALS)`."""
    a_groups, b_groups = start.get("_groups"), candidate.get("_groups")
    if not a_groups or not b_groups or len(a_groups) != len(b_groups):
        return {"lower_um": None, "share_better": 0.0, "infinite": False}
    picks = resample_blocks(len(b_groups), seed, BOOTSTRAP)
    d = _boot(a_groups, picks) - _boot(b_groups, picks)
    low = float(order_quantile(d, bound_tail(rivals)))
    return {"lower_um": None if not np.isfinite(low) else round(low, 3), "share_better": round(float((d > 0).mean()), 3),
            "infinite": False}


def beats(start: dict, candidate: dict, seed: int = 0, rivals: int = 1) -> tuple[bool, dict]:
    """Keep CANDIDATE when its p90 is lower than START's by a margin whose bootstrap lower bound is above zero and it
    lowers neither the passed share nor the covered share by more than COVERED_SLACK (two standard errors of a share
    over about 175 windows), whether or not the tier changes."""
    gain = improvement(start, candidate, seed, rivals)
    steady = (candidate["covered_share"] or 0.0) >= (start["covered_share"] or 0.0) - COVERED_SLACK \
        and (candidate["passed_share"] or 0.0) >= (start["passed_share"] or 0.0) - 1e-9
    higher = _TIER_RANK.get(candidate["tier"], 0) > _TIER_RANK.get(start["tier"], 0)
    lower = gain["lower_um"] is not None and gain["lower_um"] > 0
    return bool(higher or (lower and steady)), {**gain, "shares_not_lower": steady}


def public(read_: dict) -> dict:
    return {k: v for k, v in read_.items() if not k.startswith("_")}
