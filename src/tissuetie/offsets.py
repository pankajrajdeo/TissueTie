import threading

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from .propose.nucleus_density import WINDOW_UM, _correlation, _density, _peak

SEARCH_UM = 40.0
GATES_UM = (4.0, 8.0, 12.0)
GATE_SPACING_SHARE = 0.3
GATE_MIN_UM = 1.0
GATE_MAX_UM = GATES_UM[0]
NULL_DIRECTIONS = 8
NULL_FACTOR = 1.5
MIN_MATCHED_SHARE = 0.1
MIN_WINDOW_POINTS = 20
MIN_WINDOW_MATCHES = 8
PEAK_RATIO_MAX = 0.8
PEAK_SEPARATION_UM = 5.0
REFINE_ITERATIONS = 3
REFINE_STOP_UM = 0.05
NULL_STEP_FACTOR = 2.5
NULL_STEP_CAP_UM = 36.0
DENSITY_SIGMA_UM = 2.0
GROW_SIDES = 4
BLOCK_WINDOWS = 4
BOOTSTRAP = 200
BOOT_LEVEL = 0.95
INTERVAL_LEVEL = 0.95
INTERVAL_TAIL = (1 - INTERVAL_LEVEL) / 2
COMPARE_GATE_UM = 4.0
COMPARE_NULL_UM = 12.0
COMPARE_SQUARE_UM = 200.0
COMPARE_MIN_MATCHES = 30
COMPARE_CHANCE_FACTOR = 1.33
NEIGHBOUR_RADIUS_UM = 720.0
NEIGHBOUR_MIN = 3
NEIGHBOUR_EPS_UM = 0.5
COMMON_MIN_WINDOWS = 8
NEIGHBOUR_THRESHOLD = 2.0
NOT_MEASURABLE, INCONCLUSIVE, MEASURED = 0, 1, 2
TREE_CACHE_MAX = 6000
_TREES: dict = {}
_TREES_LOCK = threading.Lock()


def match(nuc: np.ndarray, pts: np.ndarray, radius: float) -> tuple[np.ndarray, np.ndarray]:
    """Mutual nearest neighbours within RADIUS: (index into pts, index into nuc)."""
    if len(nuc) == 0 or len(pts) == 0:
        return np.zeros(0, int), np.zeros(0, int)
    d1, j = cKDTree(nuc).query(pts, distance_upper_bound=radius)
    ok = np.isfinite(d1)
    idx, j = np.flatnonzero(ok), j[ok]
    _, back = cKDTree(pts).query(nuc[j])
    mutual = back == idx
    return idx[mutual], j[mutual]


def nuclei_tree(nuc: np.ndarray) -> tuple:
    """The k-d tree and the median nearest-neighbour distance of an array of H&E nuclei, built once per array: the arrays of
    a window are cached by the reader, so every measurement of the window reuses them."""
    with _TREES_LOCK:
        hit = _TREES.get(id(nuc))
        if hit is not None and hit[0] is nuc:
            return hit[1], hit[2]
    tree = cKDTree(nuc) if len(nuc) else None
    spacing = float(np.median(tree.query(nuc, k=2)[0][:, 1])) if len(nuc) >= 3 else 0.0
    with _TREES_LOCK:
        if len(_TREES) >= TREE_CACHE_MAX:
            _TREES.clear()
        _TREES[id(nuc)] = (nuc, tree, spacing)
    return tree, spacing


class Tile:
    """One window's H&E nuclei and landmarks with their k-d trees, so that the landmarks moved by any shift are matched with two
    queries and no tree is built: a mutual nearest neighbour of pts + shift is found by querying the landmarks' tree at the
    nuclei minus the shift."""

    def __init__(self, nuc: np.ndarray, pts: np.ndarray):
        self.nuc, self.pts = nuc, pts
        self.nuc_tree, self.spacing = nuclei_tree(nuc)
        self.pts_tree = cKDTree(pts) if len(pts) else None

    def match(self, shift: np.ndarray, radius: float) -> tuple[np.ndarray, np.ndarray]:
        if self.nuc_tree is None or self.pts_tree is None:
            return np.zeros(0, int), np.zeros(0, int)
        d1, j = self.nuc_tree.query(self.pts + shift, distance_upper_bound=radius)
        ok = np.isfinite(d1)
        idx, j = np.flatnonzero(ok), j[ok]
        _, back = self.pts_tree.query(self.nuc[j] - shift)
        mutual = back == idx
        return idx[mutual], j[mutual]


def nearest_spacing(nuc: np.ndarray) -> float:
    if len(nuc) < 3:
        return 0.0
    return float(np.median(cKDTree(nuc).query(nuc, k=2)[0][:, 1]))


def _null_step_for(spacing: float, gate: float, margin: float = SEARCH_UM) -> float:
    return float(min(max(2.0 * spacing, NULL_STEP_FACTOR * gate), min(NULL_STEP_CAP_UM, 0.9 * margin)))


def null_shifts(step: float) -> np.ndarray:
    angles = np.arange(NULL_DIRECTIONS) * 2 * np.pi / NULL_DIRECTIONS
    return step * np.stack([np.cos(angles), np.sin(angles)], axis=1)


def layer_spacing(tiles: list) -> float:
    spacing = [nearest_spacing(t[1]) for t in tiles if len(t[1]) >= 3]
    return float(np.median(spacing)) if spacing else 0.0


def gates_for(spacing: float) -> tuple[float, float, float]:
    """The ladder of match gates for landmarks that sit SPACING apart (median nearest-neighbour distance): the first gate
    is GATE_SPACING_SHARE of it, between GATE_MIN_UM and the first of GATES_UM, then twice and three times that."""
    g = float(np.clip(GATE_SPACING_SHARE * spacing, GATE_MIN_UM, GATE_MAX_UM)) if spacing > 0 else GATE_MAX_UM
    return (g, 2.0 * g, 3.0 * g)


def null_step(nuc: np.ndarray, gate: float, margin: float = SEARCH_UM) -> float:
    return float(min(max(2.0 * nearest_spacing(nuc), NULL_STEP_FACTOR * gate), min(NULL_STEP_CAP_UM, 0.9 * margin)))


def displaced(pts: np.ndarray, step: float) -> list[np.ndarray]:
    angles = np.arange(NULL_DIRECTIONS) * 2 * np.pi / NULL_DIRECTIONS
    return [pts + step * np.array([np.cos(a), np.sin(a)]) for a in angles]


def peak_ratio(win: np.ndarray, centre: tuple[float, float]) -> float:
    """The height of the second-highest local maximum of WIN at least PEAK_SEPARATION_UM from the highest one,
    over the highest one's height (1 when WIN has no second maximum or the highest is not positive)."""
    top = float(win.max())
    if top <= 0:
        return 1.0
    local = (ndimage.maximum_filter(win, size=3) == win)
    iy, ix = np.nonzero(local)
    far = np.hypot(ix - (win.shape[1] // 2 + centre[0]), iy - (win.shape[0] // 2 + centre[1])) > PEAK_SEPARATION_UM
    if not far.any():
        return 0.0
    return float(win[iy[far], ix[far]].max()) / top


def _on_a_peak(win: np.ndarray, at: tuple[float, float], search: int) -> bool:
    iy, ix = int(round(at[1] + search)), int(round(at[0] + search))
    r = int(PEAK_SEPARATION_UM / 2)
    near = win[max(iy - r, 0):iy + r + 1, max(ix - r, 0):ix + r + 1]
    return bool(near.size and float(near.max()) >= PEAK_RATIO_MAX * float(win.max()))


def _surface(tiles: list, margin: float, search: float) -> np.ndarray:
    size = int(WINDOW_UM + 2 * margin)
    total = None
    for nuc, pts, x0, y0 in tiles:
        origin = np.array([x0 - margin, y0 - margin])
        win = _correlation(_density(nuc - origin, size, DENSITY_SIGMA_UM), _density(pts - origin, size, DENSITY_SIGMA_UM),
                           int(search))
        total = win if total is None else total + win
    return total


def _refine(tiles: list, start: np.ndarray, gate: float) -> np.ndarray:
    o = np.asarray(start, float)
    for _ in range(REFINE_ITERATIONS):
        vec = []
        for t in tiles:
            i, j = t.match(o, gate)
            vec.append(t.nuc[j] - (t.pts[i] + o))
        v = np.vstack(vec) if vec else np.zeros((0, 2))
        if len(v) < MIN_WINDOW_MATCHES:
            break
        step = np.median(v, axis=0)
        o = o + step
        if np.hypot(*step) < REFINE_STOP_UM:
            break
    return o


def _agreement(tiles: list, o: np.ndarray, gate: float, margin: float, full: bool = False) -> dict:
    n = sum(len(t.pts) for t in tiles)
    real, null, dist = 0, 0.0, []
    for t in tiles:
        i, j = t.match(o, gate)
        real += len(i)
        dist.append(np.linalg.norm(t.nuc[j] - t.pts[i], axis=1))
    r = real / max(n, 1)
    out = {"matched": int(real), "matched_share": r, "distances": np.concatenate(dist) if dist else np.zeros(0)}
    if not full and (real < MIN_WINDOW_MATCHES or r < MIN_MATCHED_SHARE):
        return {**out, "ok": False, "null_share": None}
    for t in tiles:
        shifts = o + null_shifts(_null_step_for(t.spacing, gate, margin))
        null += sum(len(t.match(sh, gate)[0]) for sh in shifts) / len(shifts)
        z = null / max(n, 1)
        if not full and (r < NULL_FACTOR * z or r - z < MIN_MATCHED_SHARE):
            return {**out, "ok": False, "null_share": z}
    z = null / max(n, 1)
    return {**out, "ok": bool(r >= NULL_FACTOR * z and r - z >= MIN_MATCHED_SHARE), "null_share": z}


def window_offset(tiles: list, margin: float = SEARCH_UM, search: float = SEARCH_UM, start=None, gates=GATES_UM) -> dict:
    """The systematic offset (dx, dy) that moves the layer's landmarks onto the H&E nuclei of one window, or of several
    windows pooled (TILES are (H&E nuclei, landmarks in the window, x0, y0)): the peak of the summed density
    cross-correlation within +-SEARCH (sub-pixel), then the median vector of mutual nearest neighbours, with the gate
    widened through GATES (the ladder `GATES_UM` unless a caller gives another) until the real match count stands above the displaced copies' and the pairs' median
    vector stops moving. A window with no gate that agrees, or whose best and second-best separated peaks are
    within PEAK_RATIO_MAX of each other, is failed."""
    n_pts = sum(len(t[1]) for t in tiles)
    base = {"n_points": int(n_pts), "n_nuclei": int(sum(len(t[0]) for t in tiles))}
    if n_pts < MIN_WINDOW_POINTS or base["n_nuclei"] < MIN_WINDOW_POINTS:
        return {**base, "state": NOT_MEASURABLE, "reason": "Too few landmarks."}
    win = _surface(tiles, margin, search)
    px, py = _peak(win, int(search))
    ratio = peak_ratio(win, (px, py))
    z = float((win.max() - win.mean()) / (win.std() + 1e-9))
    base |= {"peak_ratio": round(ratio, 3), "peak_z": round(z, 2)}
    if start is None:
        dx, dy = px, py
        if ratio > PEAK_RATIO_MAX:
            return {**base, "state": INCONCLUSIVE, "reason": "Ambiguous: a second separated peak is nearly as high."}
    else:
        dx, dy = float(start[0]), float(start[1])
        if ratio > PEAK_RATIO_MAX and not _on_a_peak(win, (dx, dy), int(search)):
            return {**base, "state": INCONCLUSIVE,
                    "reason": "Ambiguous: two separated peaks are nearly as high and the offset tried sits on neither."}
    prepared = [Tile(t[0], t[1]) for t in tiles]
    for gate in gates if start is None else gates[:1]:
        if start is not None and not _agreement(prepared, np.array([dx, dy]), gate, margin)["ok"]:
            break
        o = _refine(prepared, np.array([dx, dy]), gate)
        ag = _agreement(prepared, o, gate, margin)
        if ag["ok"]:
            return {**base, "state": MEASURED, "offset": (float(o[0]), float(o[1])), "err": float(np.hypot(*o)),
                    "gate_um": gate, "matched": ag["matched"], "matched_share": round(ag["matched_share"], 4),
                    "null_share": round(ag["null_share"], 4), "distances": ag["distances"]}
    return {**base, "state": INCONCLUSIVE, "reason": "No clear agreement with the nuclei beyond the displaced copies."}


def group_windows(sparse: list, n_points: list, n_nuclei: list, side: float = WINDOW_UM,
                  sides: int = GROW_SIDES) -> list[list[int]]:
    """Groups of indices into SPARSE (window corners) that hold between them enough landmarks and nuclei: a seed takes
    its nearest unused neighbours until they do, as long as the group's windows span at most SIDES sides."""
    reach = (sides - 1) * side
    used = np.zeros(len(sparse), bool)
    corners = np.asarray(sparse, float).reshape(-1, 2)
    out = []
    for s in range(len(sparse)):
        if used[s]:
            continue
        order = np.argsort(np.hypot(*(corners - corners[s]).T))
        group, pts, nuc = [s], n_points[s], n_nuclei[s]
        for k in order:
            if pts >= MIN_WINDOW_POINTS and nuc >= MIN_WINDOW_POINTS:
                break
            if k == s or used[k]:
                continue
            c = corners[group + [int(k)]]
            if (c.max(axis=0) - c.min(axis=0)).max() <= reach:
                group.append(int(k))
                pts, nuc = pts + n_points[k], nuc + n_nuclei[k]
        out.append(group)
        used[group] = True
    return out


def _quantile(values: np.ndarray, q: float) -> float:
    return float(np.quantile(values, q, method="inverted_cdf")) if len(values) else float("nan")


def order_quantile(values: np.ndarray, q: float) -> float:
    v = np.sort(np.asarray(values, float))
    return float(v[int(np.floor(q * (len(v) - 1)))]) if len(v) else float("inf")


def blocks_of(xy: np.ndarray) -> np.ndarray:
    """Block number per window corner: the 4 by 4 windows around it, so a resample keeps neighbours together."""
    b = np.floor(np.asarray(xy, float) / (BLOCK_WINDOWS * WINDOW_UM)).astype(int)
    _, inv = np.unique(b, axis=0, return_inverse=True)
    return inv.ravel()


def resample_blocks(n_blocks: int, seed: int, n: int = BOOTSTRAP) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, max(n_blocks, 1), (n, n_blocks)) if n_blocks else np.zeros((0, 0), int)


def boot_stat(err: np.ndarray, block: np.ndarray, picks: np.ndarray, q: float) -> np.ndarray:
    """The Q quantile of window errors over each resample of blocks (inf where the resample holds none)."""
    groups = [err[block == b] for b in range(int(block.max()) + 1)] if len(block) else []
    out = np.full(len(picks), np.inf)
    for r, idx in enumerate(picks):
        pooled = np.concatenate([groups[i] for i in idx]) if len(idx) else np.zeros(0)
        if len(pooled):
            out[r] = _quantile(pooled, q)
    return out


def neighbour_reference(centres: np.ndarray, offsets: np.ndarray, usable: np.ndarray, radius: float = NEIGHBOUR_RADIUS_UM,
                        minimum: int = NEIGHBOUR_MIN, eps: float = NEIGHBOUR_EPS_UM) -> dict:
    """For every unit, the median offset of the USABLE units (other than itself) within RADIUS of its centre, how many
    there are, and the normalised residual of its own offset against them: the larger over the two components of
    |own - median| / (median absolute deviation of the neighbours + EPS) (the normalised median test of Westerweel and
    Scarano 2005). Units with fewer than MINIMUM neighbours have no reference (nan)."""
    n = len(centres)
    med, resid, count = np.full((n, 2), np.nan), np.full(n, np.nan), np.zeros(n, int)
    if n == 0 or not usable.any():
        return {"median": med, "residual": resid, "count": count}
    idx = np.flatnonzero(usable)
    tree = cKDTree(centres[idx])
    for i, near in enumerate(tree.query_ball_point(centres, radius)):
        near = [idx[k] for k in near if idx[k] != i]
        count[i] = len(near)
        if len(near) < minimum:
            continue
        v = offsets[near]
        m = np.median(v, axis=0)
        mad = np.median(np.abs(v - m), axis=0)
        med[i] = m
        if not np.isnan(offsets[i]).any():
            resid[i] = float(np.max(np.abs(offsets[i] - m) / (mad + eps)))
    return {"median": med, "residual": resid, "count": count}


def sentence(*parts) -> str | None:
    """PARTS joined with semicolons as one sentence: it starts with a capital and ends with a full stop."""
    text = "; ".join(" ".join(str(p).split()).rstrip(".") for p in parts if p and str(p).strip())
    return text[0].upper() + text[1:] + "." if text else None


def shown(value: float, need: float) -> tuple[str, str]:
    """VALUE and NEED with the fewest decimals (two to five) at which they print differently, so that a reason never says
    a share is 0.86 and the tier needs 0.86."""
    for d in range(2, 6):
        a, b = f"{value:.{d}f}", f"{need:.{d}f}"
        if a != b or value == need:
            return a, b
    return a, b


def summarise(recs: dict, limits: tuple[float, float], seed: int = 0, bootstrap: bool = True) -> dict:
    """What a section's windows say. RECS: arrays over every in-scope window (`state`, `err` as offset length, `block`)
    and its units. covered_share is the measured windows over those with enough landmarks (measured and
    inconclusive); passed_share at a limit is the measured windows within it over the measured ones (an inconclusive
    window has no offset and is never counted as over a limit); the registration error is the median and observed 90th
    percentile of the measured windows' offset lengths."""
    state, err = recs["state"], recs["err"]
    n = len(state)
    ok = state == MEASURED
    n_ok, n_inc = int(ok.sum()), int((state == INCONCLUSIVE).sum())
    enough = n_ok + n_inc
    out = {"n_windows": int(n), "n_measurable": enough, "n_measured": n_ok, "n_inconclusive": n_inc,
           "n_not_measurable": int((state == NOT_MEASURABLE).sum()),
           "n_ambiguous": int(sum(1 for r in recs["reason"] if r.startswith("Ambiguous"))),
           "covered_share": round(n_ok / enough, 4) if enough else 0.0,
           "inconclusive_share": round(n_inc / enough, 4) if enough else 0.0}
    if n_ok == 0:
        return {**out, "passed_share": [None for _ in limits], "median_um": None, "p90_um": None}
    e = err[ok]
    out["passed_share"] = [round(float((e <= lim).mean()), 4) for lim in limits]
    out["median_um"] = _quantile(e, 0.5)
    out["p90_um"] = _quantile(e, 0.9)
    if bootstrap:
        blk = _renumber(recs["block"][ok])
        picks = resample_blocks(int(blk.max()) + 1, seed)
        p90, med = boot_stat(e, blk, picks, 0.9), boot_stat(e, blk, picks, 0.5)
        out["p90_interval_um"] = [order_quantile(p90, INTERVAL_TAIL), order_quantile(p90, 1 - INTERVAL_TAIL)]
        out["median_interval_um"] = [order_quantile(med, INTERVAL_TAIL), order_quantile(med, 1 - INTERVAL_TAIL)]
        out["n_blocks"] = int(blk.max()) + 1
        out["resamples"] = len(picks)
        out["_boot_p90"] = p90
    return out


def _renumber(block: np.ndarray) -> np.ndarray:
    _, inv = np.unique(block, return_inverse=True)
    return inv.ravel()


def bound_tail(rivals: int = 1) -> float:
    """The tail of the one-sided bound when an incumbent is compared with RIVALS rivals on the same windows: the level
    1 - BOOT_LEVEL divided by the number of rivals (Bonferroni), so the chance that any rival replaces the incumbent
    through noise stays near that level."""
    return (1.0 - BOOT_LEVEL) / max(int(rivals), 1)


def paired_gain(start: dict, cand: dict, seed: int = 0, q: float = 0.9, common: bool = False, rivals: int = 1) -> dict:
    """How much lower the candidate's Q quantile of window errors is than the start's, over blocks resampled together
    (windows measurable in neither count as no change); `lower_um` is the BOOT_LEVEL one-sided bound and `infinite`
    says the start has no finite value where the candidate has. With COMMON only the windows measured under both are
    compared (a candidate that reads more windows gains nothing by it) and fewer than COMMON_MIN_WINDOWS of them give
    no bound. With RIVALS rivals compared against the same start, `lower_um` is the bound at level
    `bound_tail(RIVALS)`."""
    keys = {}
    for tag, r in (("a", start), ("b", cand)):
        for x, y, s, e in zip(r["x"], r["y"], r["state"], r["err"]):
            keys.setdefault((float(x), float(y)), {})[tag] = (s, e)
    if not keys:
        return {"lower_um": None, "share_better": 0.0, "infinite": False}
    names = sorted(keys)
    a = np.array([keys[k].get("a", (NOT_MEASURABLE, np.nan))[1] if keys[k].get("a", (0,))[0] != NOT_MEASURABLE else np.nan
                  for k in names])
    b = np.array([keys[k].get("b", (NOT_MEASURABLE, np.nan))[1] if keys[k].get("b", (0,))[0] != NOT_MEASURABLE else np.nan
                  for k in names])
    if common:
        state_a = np.array([keys[k].get("a", (NOT_MEASURABLE, 0))[0] for k in names])
        state_b = np.array([keys[k].get("b", (NOT_MEASURABLE, 0))[0] for k in names])
        use = (state_a == MEASURED) & (state_b == MEASURED)
        if int(use.sum()) < COMMON_MIN_WINDOWS:
            return {"lower_um": None, "share_better": 0.0, "infinite": False, "n_common": int(use.sum())}
    else:
        use = ~(np.isnan(a) & np.isnan(b))
    if not use.any():
        return {"lower_um": None, "share_better": 0.0, "infinite": False, **({"n_common": 0} if common else {})}
    a, b = np.where(np.isnan(a), np.inf, a)[use], np.where(np.isnan(b), np.inf, b)[use]
    blk = _renumber(blocks_of(np.array(names)[use]))
    picks = resample_blocks(int(blk.max()) + 1, seed)
    sa, sb = boot_stat(a, blk, picks, q), boot_stat(b, blk, picks, q)
    with np.errstate(invalid="ignore"):
        d = np.where(np.isinf(sa) & np.isinf(sb), 0.0, sa - sb)
    low = order_quantile(d, bound_tail(rivals))
    return {"lower_um": None if not np.isfinite(low) else round(float(low), 3),
            "share_better": round(float((d > 0).mean()), 3), "infinite": bool(np.isposinf(low)),
            **({"n_common": int(use.sum())} if common else {})}


def union_gain(start: dict, cand: dict, seed: int = 0, cap_um: float = SEARCH_UM, rivals: int = 1) -> dict:
    """The candidate against the start over the windows either one reads: a window one of them does not read counts at
    CAP_UM (the largest offset a window can report), the same for both. `mean_um` is the mean over those windows of the
    start's value minus the candidate's, `lower_um` its BOOT_LEVEL one-sided bound over blocks resampled together, and
    `common_upper_um` the upper bound of the same difference over the windows both read (None under COMMON_MIN_WINDOWS of
    them): a candidate that is worse where both read has an upper bound below zero."""
    keys = {}
    for tag, r in (("a", start), ("b", cand)):
        for x, y, s, e in zip(r["x"], r["y"], r["state"], r["err"]):
            keys.setdefault((float(x), float(y)), {})[tag] = float(e) if s == MEASURED else None
    names = sorted(k for k, v in keys.items() if v.get("a") is not None or v.get("b") is not None)
    if not names:
        return {"lower_um": None, "mean_um": None, "common_upper_um": None, "n_only_start": 0, "n_only_candidate": 0, "n_both": 0,
                "cap_um": cap_um}
    a = np.array([cap_um if keys[k].get("a") is None else keys[k]["a"] for k in names])
    b = np.array([cap_um if keys[k].get("b") is None else keys[k]["b"] for k in names])
    both = np.array([keys[k].get("a") is not None and keys[k].get("b") is not None for k in names])
    d = a - b
    blk = _renumber(blocks_of(np.array(names)))
    picks = resample_blocks(int(blk.max()) + 1, seed)

    def boot(values, block, n_blocks):
        total = np.array([values[block == i].sum() for i in range(n_blocks)])
        count = np.array([(block == i).sum() for i in range(n_blocks)])
        s = total[picks].sum(axis=1) if len(picks) else np.zeros(0)
        c = count[picks].sum(axis=1) if len(picks) else np.zeros(0)
        return np.where(c > 0, s / np.maximum(c, 1), np.nan)

    mean = boot(d, blk, int(blk.max()) + 1)
    low = order_quantile(mean[np.isfinite(mean)], bound_tail(rivals))
    upper = None
    if int(both.sum()) >= COMMON_MIN_WINDOWS:
        cb = _renumber(blk[both])
        cp = resample_blocks(int(cb.max()) + 1, seed)
        total = np.array([d[both][cb == i].sum() for i in range(int(cb.max()) + 1)])
        count = np.array([(cb == i).sum() for i in range(int(cb.max()) + 1)])
        m = total[cp].sum(axis=1) / np.maximum(count[cp].sum(axis=1), 1)
        upper = round(float(order_quantile(m, BOOT_LEVEL)), 3)
    return {"lower_um": None if not np.isfinite(low) else round(float(low), 3), "mean_um": round(float(d.mean()), 3),
            "common_upper_um": upper, "n_only_start": int((~both & np.array([keys[k].get("a") is not None for k in names])).sum()),
            "n_only_candidate": int((~both & np.array([keys[k].get("b") is not None for k in names])).sum()),
            "n_both": int(both.sum()), "cap_um": cap_um}


def comparison_squares(tiles_info: list) -> dict:
    """The median, over COMPARE_SQUARE_UM squares, of the length of the median offset vector of mutual nearest neighbours
    within COMPARE_GATE_UM under the transform as given, for squares with at least COMPARE_MIN_MATCHES matches and
    a match count at least COMPARE_CHANCE_FACTOR times that of copies displaced by COMPARE_NULL_UM. TILES_INFO: per
    window (centre, vectors nucleus - landmark, positions of the landmarks, chance count)."""
    cells = {}
    for centre, vec, pos, null in tiles_info:
        for v, p in zip(vec, pos):
            cells.setdefault(tuple(np.floor(p / COMPARE_SQUARE_UM).astype(int)), [[], 0.0])[0].append(v)
        cells.setdefault(tuple(np.floor(np.asarray(centre) / COMPARE_SQUARE_UM).astype(int)), [[], 0.0])[1] += null
    lengths = [float(np.hypot(*np.median(np.array(v), axis=0))) for v, z in cells.values()
               if len(v) >= COMPARE_MIN_MATCHES and len(v) >= COMPARE_CHANCE_FACTOR * z]
    return {"median_um": round(float(np.median(lengths)), 3) if lengths else None, "n_squares": len(lengths),
            "n_squares_seen": len(cells), "square_um": COMPARE_SQUARE_UM, "gate_um": COMPARE_GATE_UM,
            "min_matches": COMPARE_MIN_MATCHES,
            "name": "median over 200 um squares of the length of the median offset vector, for comparison with other tools"}


def window_comparison(nuc: np.ndarray, pts: np.ndarray, centre: tuple[float, float]) -> tuple:
    t = Tile(nuc, pts)
    i, j = t.match(np.zeros(2), COMPARE_GATE_UM)
    null = float(np.mean([len(t.match(sh, COMPARE_GATE_UM)[0]) for sh in null_shifts(COMPARE_NULL_UM)]))
    return centre, nuc[j] - pts[i], pts[i], null


def peak_profile(win: np.ndarray, search: int) -> dict:
    """Where WIN (a score over shifts, centre = no shift) peaks, sub-pixel, and how sharp the peak is: its height over the
    mean in units of the standard deviation of WIN."""
    dx, dy = _peak(win, search)
    return {"offset": (round(float(dx), 3), round(float(dy), 3)),
            "sharpness": round(float((win.max() - win.mean()) / (win.std() + 1e-9)), 2)}
