import numpy as np
from scipy import fft, ndimage

from .. import cost, threads
from ..stain import hed
from ..tissue import dilate, erode, fill_holes
from ..transforms import base_matrix
from .base import Candidate

REGISTERED = False
COARSE_UM = 32.0
FINE_UM = 8.0
MIRRORS = (False, True)
ROTATIONS_DEG = tuple(float(v) for v in np.arange(0.0, 360.0, 5.0))
SCALES = (0.90, 1.00, 1.10)
OVERLAP_MIN = 0.3
COARSE_KEEP = 6
NULL_FACTOR = 1.3
NULL_SEEDS = 3
NULL_ROTATION_STEP_DEG = 15.0
MAX_CANDIDATES = 3
SECOND_MIN_SHARE = 0.7
MERGE_UM = 96.0
SUPPRESS_DEG = 15.0
SMOOTH_PX = 1.0
SUPPORT_UM = 64.0
REFINE_DEG = tuple(float(v) for v in np.arange(-3.0, 3.01, 0.5))
REFINE_SCALE = tuple(float(v) for v in np.round(np.arange(-0.03, 0.0301, 0.01), 4))
FINE_SMOOTH_UM = 16.0
FINE_WINDOW_PX = 6
FINE_SAMPLES = 12000
MAX_POINTS = 300000
MIN_POINTS = 50
IDENTITY_TOLERANCE = 1e-6
BAND_ROWS = 512


def available() -> bool:
    return True


def _turn(deg: float) -> np.ndarray:
    a = np.radians(deg)
    return np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])


def _linear(mirror: bool, deg: float, scale: float) -> np.ndarray:
    return scale * _turn(deg) @ np.diag([-1.0 if mirror else 1.0, 1.0])


def _angle_between(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def he_map(pyr, um: float) -> np.ndarray:
    """Haematoxylin optical density of the whole H&E at UM per pixel."""
    img = pyr.at_resolution(um)
    out = np.empty(img.shape[:2], np.float32)
    for y in range(0, img.shape[0], BAND_ROWS):
        out[y:y + BAND_ROWS] = np.maximum(hed(img[y:y + BAND_ROWS, :, :3])[..., 0], 0)
    return out


def _tissue_at(tissue, um: float, shape: tuple) -> np.ndarray:
    f = max(1, int(round(um / tissue.um_per_px)))
    m = tissue.mask
    h, w = m.shape[0] // f, m.shape[1] // f
    coarse = m[:h * f, :w * f].reshape(h, f, w, f).mean(axis=(1, 3)) >= 0.5
    out = np.zeros(shape, bool)
    hh, ww = min(shape[0], h), min(shape[1], w)
    out[:hh, :ww] = coarse[:hh, :ww]
    return out


def _support(a: np.ndarray, um: float) -> np.ndarray:
    r = SUPPORT_UM / um
    return fill_holes(erode(dilate(a > 0, r), r))


def _grid(q: np.ndarray, um: float, lo: np.ndarray) -> tuple[np.ndarray, tuple]:
    idx = np.floor((q - lo) / um).astype(np.int64)
    ny, nx = int(idx[:, 1].max()) + 1, int(idx[:, 0].max()) + 1
    return idx, (ny, nx)


def _centred(a: np.ndarray, m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    mf = m.astype(np.float32)
    n = float(mf.sum())
    if n <= 0:
        return np.zeros_like(a, np.float32), mf
    mean = float((a * mf).sum() / n)
    return ((a - mean) * mf).astype(np.float32), mf


class _Fixed:
    """The H&E side of the masked normalised cross-correlation (Padfield 2012), transformed once for a padded size."""

    def __init__(self, f: np.ndarray, m: np.ndarray, shape: tuple):
        self.f, self.m = _centred(f, m)
        self.rows, self.cols = self.f.shape
        self.shape = shape
        self.area = float(self.m.sum())
        self.ff = fft.rfft2(self.f, shape)
        self.ff2 = fft.rfft2(self.f * self.f, shape)
        self.fm = fft.rfft2(self.m, shape)


def _ncc_peak(fixed: _Fixed, g: np.ndarray, mg: np.ndarray, area_min: float) -> tuple | None:
    """The best translation of the moving map G (with its support MG) over the fixed map, by masked normalised
    cross-correlation in the Fourier domain, over placements whose overlap is at least OVERLAP_MIN of the smaller support."""
    shape = fixed.shape
    g, mg = _centred(g, mg > 0)
    fg, fg2, fmg = fft.rfft2(g, shape), fft.rfft2(g * g, shape), fft.rfft2(mg, shape)
    n = fft.irfft2(fixed.fm * np.conj(fmg), shape)
    sf = fft.irfft2(fixed.ff * np.conj(fmg), shape)
    sg = fft.irfft2(fixed.fm * np.conj(fg), shape)
    num = fft.irfft2(fixed.ff * np.conj(fg), shape)
    ok = n >= OVERLAP_MIN * area_min
    n_safe = np.where(ok, n, 1.0)
    num -= sf * sg / n_safe
    vf = fft.irfft2(fixed.ff2 * np.conj(fmg), shape)
    vf -= sf * sf / n_safe
    vg = fft.irfft2(fixed.fm * np.conj(fg2), shape)
    vg -= sg * sg / n_safe
    den = np.sqrt(np.maximum(vf, 0) * np.maximum(vg, 0))
    ok &= den > 1e-6
    score = np.where(ok, num / np.maximum(den, 1e-12), -1.0)
    k = np.unravel_index(int(np.argmax(score)), shape)
    best = float(score[k])
    if best <= -1.0:
        return None
    ty = int(k[0]) if k[0] < fixed.rows else int(k[0]) - shape[0]
    tx = int(k[1]) if k[1] < fixed.cols else int(k[1]) - shape[1]
    return best, ty, tx


def _moving(p: np.ndarray, lin: np.ndarray, um: float, weight: np.ndarray | None = None) -> tuple:
    q = p @ lin.T
    lo = q.min(axis=0)
    idx, (ny, nx) = _grid(q, um, lo)
    a = np.bincount(idx[:, 1] * nx + idx[:, 0], weights=weight, minlength=ny * nx).reshape(ny, nx).astype(np.float32)
    support = _support(a, um)
    g = ndimage.gaussian_filter(a, SMOOTH_PX)
    return g * support, support, lo, q


def _pose_list(frames: list) -> list:
    poses = []
    for mirror in MIRRORS:
        for deg in ROTATIONS_DEG:
            for s in SCALES:
                poses.append({"frame": "grid", "mirror": mirror, "deg": deg, "scale": s, "lin": _linear(mirror, deg, s)})
    for name, a in frames:
        poses.append({"frame": name, "mirror": bool(np.linalg.det(a) < 0), "deg": float(np.degrees(np.arctan2(a[1, 0], a[0, 0]))),
                      "scale": float(np.sqrt(abs(np.linalg.det(a)))), "lin": a})
    return poses


def null_pose_list(poses: list) -> list:
    return [q for q in poses if q["frame"] == "grid" and abs(q["deg"] / NULL_ROTATION_STEP_DEG - round(q["deg"] / NULL_ROTATION_STEP_DEG)) < 1e-9]


def _coarse(fixed: _Fixed, p: np.ndarray, poses: list, um: float, origin_um: np.ndarray, weight: np.ndarray | None = None) -> list:
    def one(pose):
        g, support, lo, q = _moving(p, pose["lin"], um, weight)
        if support.sum() < 4:
            return None
        hit = _ncc_peak(fixed, g, support, min(fixed.area, float(support.sum())))
        if hit is None:
            return None
        ncc, ty, tx = hit
        offset = origin_um + np.array([tx, ty], float) * um - lo
        return {**pose, "ncc": ncc, "offset": offset, "centre_um": q.mean(axis=0) + offset}

    return [r for r in threads.pmap(one, poses) if r is not None]


def _distinct(found: list, keep: int) -> list:
    out = []
    for h in sorted(found, key=lambda r: -r["ncc"]):
        if all(h["mirror"] != k["mirror"] or _angle_between(h["deg"], k["deg"]) > SUPPRESS_DEG
               or np.hypot(*(h["centre_um"] - k["centre_um"])) > MERGE_UM for k in out):
            out.append(h)
        if len(out) >= keep:
            break
    return out


def _null_points(p: np.ndarray, rng: np.random.Generator, um: float = COARSE_UM, weight: np.ndarray | None = None) -> np.ndarray:
    """The same number of cells drawn over the layer's own support from a density with the layer's own spatial spectrum
    and random phases: the layer's smoothness and outline are kept, its alignment with any image is not."""
    g, support, lo, q = _moving(p, np.eye(2), um, weight)
    spectrum = np.abs(fft.rfft2(g - g[support].mean()))
    noise = fft.rfft2(rng.standard_normal(g.shape).astype(np.float32))
    surrogate = fft.irfft2(spectrum * np.exp(1j * np.angle(noise)), g.shape)
    weight = np.where(support, np.maximum(surrogate - surrogate[support].min(), 0.0), 0.0)
    flat = weight.ravel() / weight.sum()
    pick = rng.choice(flat.size, len(p), p=flat)
    ys, xs = np.divmod(pick, g.shape[1])
    return np.stack([xs + rng.random(len(p)), ys + rng.random(len(p))], axis=1) * um + lo


def _fine_layer(p: np.ndarray, rng: np.random.Generator, weight: np.ndarray | None = None) -> tuple:
    """Smoothed nucleus density of the layer at FINE_UM in the layer's own frame, and the sample points drawn from its support."""
    g, support, lo, q = _moving(p, np.eye(2), FINE_UM, weight)
    cell = np.floor((p - lo) / FINE_UM).astype(np.int64)
    sm = ndimage.gaussian_filter(np.bincount(cell[:, 1] * g.shape[1] + cell[:, 0], weights=weight, minlength=g.size)
                                 .reshape(g.shape).astype(np.float32), FINE_SMOOTH_UM / FINE_UM)
    ys, xs = np.nonzero(support)
    pick = rng.choice(len(ys), min(FINE_SAMPLES, len(ys)), replace=False)
    u = np.stack([xs[pick] + 0.5, ys[pick] + 0.5], axis=1) * FINE_UM + lo
    values = sm[ys[pick], xs[pick]]
    return u, values.astype(np.float32), float(support.sum()) * FINE_UM ** 2


def _refine_one(pyr, tissue, h: dict, u: np.ndarray, gv: np.ndarray, area_layer: float, c0: np.ndarray) -> dict | None:
    ur = u
    reach = float(np.sqrt((ur ** 2).sum(axis=1)).max()) * h["scale"] * 1.1
    margin = FINE_WINDOW_PX * FINE_UM + 2 * FINE_UM
    centre = h["centre_um"]
    x0, y0 = np.maximum(centre - reach - margin, 0.0)
    w_um = min(2 * (reach + margin), pyr.width * pyr.um_per_px - x0)
    h_um = min(2 * (reach + margin), pyr.height * pyr.um_per_px - y0)
    if w_um < 4 * FINE_UM or h_um < 4 * FINE_UM:
        return None
    nw, nh = int(w_um // FINE_UM), int(h_um // FINE_UM)
    img = pyr.read_um(x0, y0, nw * FINE_UM, nh * FINE_UM, nw, nh)
    od = np.maximum(hed(img[..., :3])[..., 0], 0).astype(np.float32)
    fm = _tissue_at_box(tissue, x0, y0, nw, nh)
    if fm.sum() < 16:
        return None
    od = ndimage.gaussian_filter(od, FINE_SMOOTH_UM / FINE_UM) * fm
    mean = float(od[fm].mean())
    f = np.where(fm, od - mean, 0.0).astype(np.float32)
    area_he = float(fm.sum()) * FINE_UM ** 2
    need = OVERLAP_MIN * min(1.0, area_he / max(area_layer, 1.0))
    r = FINE_WINDOW_PX
    dy, dx = np.meshgrid(np.arange(-r, r + 1), np.arange(-r, r + 1), indexing="ij")
    dy, dx = dy.ravel(), dx.ravel()
    gc = gv - gv.mean()

    def evaluate(lin, tau):
        pos = ur @ lin.T + tau
        ix = np.round((pos[:, 0] - x0) / FINE_UM).astype(np.int64)
        iy = np.round((pos[:, 1] - y0) / FINE_UM).astype(np.int64)
        yy, xx = iy[:, None] + dy[None], ix[:, None] + dx[None]
        inside = (yy >= 0) & (yy < nh) & (xx >= 0) & (xx < nw)
        yy, xx = np.clip(yy, 0, nh - 1), np.clip(xx, 0, nw - 1)
        w = inside & fm[yy, xx]
        fv = np.where(w, f[yy, xx], 0.0)
        n = w.sum(axis=0).astype(np.float64)
        gw = np.where(w, gc[:, None], 0.0)
        sf, sg = fv.sum(axis=0), gw.sum(axis=0)
        num = (fv * gw).sum(axis=0) - sf * sg / np.maximum(n, 1)
        vf = (fv * fv).sum(axis=0) - sf ** 2 / np.maximum(n, 1)
        vg = (gw * gw).sum(axis=0) - sg ** 2 / np.maximum(n, 1)
        den = np.sqrt(np.maximum(vf, 0) * np.maximum(vg, 0))
        score = np.where((n >= need * len(u)) & (den > 1e-9), num / np.maximum(den, 1e-12), -1.0)
        k = int(np.argmax(score))
        return float(score[k]), np.array([dx[k], dy[k]], float) * FINE_UM

    best = None
    state = {"deg": h["deg"], "scale": h["scale"], "tau": h["offset"].copy()}

    def sweep(grid, key):
        nonlocal best
        for d in grid:
            deg = state["deg"] + (d if key == "deg" else 0.0)
            scale = state["scale"] + (d if key == "scale" else 0.0)
            lin = _fixed_lin(h, deg, scale)
            ncc, shift = evaluate(lin, state["tau"])
            if best is None or ncc > best["ncc"]:
                best = {"ncc": ncc, "deg": deg, "scale": scale, "lin": lin, "offset": state["tau"] + shift}
        state.update(deg=best["deg"], scale=best["scale"], tau=best["offset"])
    sweep(REFINE_DEG, "deg")
    sweep(REFINE_SCALE, "scale")
    sweep(REFINE_DEG, "deg")
    if best is None or best["ncc"] <= -1.0:
        return None
    return {**h, **best, "coarse_ncc": h["ncc"], "centre_um": best["offset"]}


def _fixed_lin(h: dict, deg: float, scale: float) -> np.ndarray:
    base = h["lin"] / max(h["scale"], 1e-9)
    return scale * _turn(deg - h["deg"]) @ base


def _tissue_at_box(tissue, x0: float, y0: float, nw: int, nh: int) -> np.ndarray:
    ys = ((y0 + (np.arange(nh) + 0.5) * FINE_UM) / tissue.um_per_px).astype(np.int64)
    xs = ((x0 + (np.arange(nw) + 0.5) * FINE_UM) / tissue.um_per_px).astype(np.int64)
    m = tissue.mask
    return m[np.clip(ys, 0, m.shape[0] - 1)[:, None], np.clip(xs, 0, m.shape[1] - 1)[None]]


def _matrix(h: dict, c0: np.ndarray) -> list:
    m = np.eye(3)
    m[:2, :2] = h["lin"]
    m[:2, 2] = h["offset"] - h["lin"] @ c0
    return m.tolist()


def candidates(pyr, tissue, points: np.ndarray, start: dict, *, start_supplied: bool, seed: int = 0,
               weights: np.ndarray | None = None) -> tuple[list, dict]:
    """Similarity candidates from the match of the H&E's haematoxylin density with the layer's nucleus density over every
    mirror state, every rotation in ROTATIONS_DEG, SCALES, and the start's and the identity frame's own linear parts: masked
    normalised cross-correlation (Padfield's method) at COARSE_UM per pixel over every translation with an overlap of at
    least OVERLAP_MIN of the smaller support, the COARSE_KEEP best distinct poses above NULL_FACTOR times the chance level of
    the same search on the layer's cells scattered over their own support, each refined at FINE_UM per pixel."""
    pts = np.asarray(points, float)
    rng = np.random.default_rng(seed)
    w = None if weights is None else np.asarray(weights, float)
    if len(pts) > MAX_POINTS:
        pick = rng.choice(len(pts), MAX_POINTS, replace=False)
        pts, w = pts[pick], None if w is None else w[pick]
    if len(pts) < MIN_POINTS:
        return [], {"skipped": f"fewer than {MIN_POINTS} layer points"}
    c0 = pts.mean(axis=0)
    p = pts - c0
    a_start = np.asarray(base_matrix(start), float)[:2, :2]
    frames = [("start", a_start)]
    if np.abs(a_start - np.eye(2)).max() > IDENTITY_TOLERANCE:
        frames.append(("identity", np.eye(2)))
    with cost.stage("density_coarse"):
        coarse_he = he_map(pyr, COARSE_UM)
        mask = _tissue_at(tissue, COARSE_UM, coarse_he.shape)
        if mask.sum() < 16:
            return [], {"skipped": "no tissue at the coarse scale"}
        reach = float(np.sqrt((p ** 2).sum(axis=1)).max()) * max(max(SCALES), max(float(np.abs(a).sum(axis=1).max()) for _, a in frames))
        side = int(np.ceil(2 * reach / COARSE_UM)) + 4
        shape = (fft.next_fast_len(coarse_he.shape[0] + side), fft.next_fast_len(coarse_he.shape[1] + side))
        fixed = _Fixed(ndimage.gaussian_filter(coarse_he, SMOOTH_PX), mask, shape)
        poses = _pose_list(frames)
        found = _coarse(fixed, p, poses, COARSE_UM, np.zeros(2), w)
        null_poses = null_pose_list(poses)
        draws = []
        for k in range(NULL_SEEDS):
            shuffled = _null_points(p, np.random.default_rng(seed + 1 + k), weight=w)
            null = _coarse(fixed, shuffled - shuffled.mean(axis=0), null_poses, COARSE_UM, np.zeros(2))
            if null:
                draws.append(max(r["ncc"] for r in null))
        chance = float(np.mean(draws)) if draws else 0.0
        top = _distinct(found, COARSE_KEEP)
    if not top:
        return [], {"skipped": "no pose could be correlated", "poses": len(poses)}
    survivors = [h for h in top if h["ncc"] > NULL_FACTOR * chance]
    info = {"poses": len(poses), "chance_ncc": round(chance, 4), "best_coarse_ncc": round(top[0]["ncc"], 4),
            "kept": len(survivors), "null_factor": NULL_FACTOR}
    if not survivors:
        return [], {**info, "skipped": "no pose beat the chance level of the same search on a layer with the same spectrum and random phases"}
    with cost.stage("density_fine"):
        u, gv, area_layer = _fine_layer(p, rng, w)
        refined = [r for r in threads.pmap(lambda h: _refine_one(pyr, tissue, h, u, gv, area_layer, c0), survivors) if r is not None]
    if not refined:
        return [], {**info, "skipped": "no pose survived the refinement"}
    refined.sort(key=lambda r: -r["ncc"])
    distinct = []
    for r in refined:
        if all(r["mirror"] != d["mirror"] or _angle_between(r["deg"], d["deg"]) > 1.0 or abs(r["scale"] - d["scale"]) > 0.02
               or np.hypot(*(r["offset"] - d["offset"])) > MERGE_UM for d in distinct):
            distinct.append(r)
    out = []
    for i, r in enumerate(distinct[:MAX_CANDIDATES]):
        if i and r["ncc"] < SECOND_MIN_SHARE * distinct[0]["ncc"]:
            break
        others = [x["ncc"] for x in distinct if x is not r]
        ratio = None if not others else round(r["ncc"] / max(max(others), 1e-9), 3)
        out.append(Candidate(
            name="density.similarity" if i == 0 else f"density_{i + 1}.similarity", proposer="density", family="similarity",
            method=f"Haematoxylin density of the H&E against the layer's nucleus density, {'mirrored, ' if r['mirror'] else ''}"
                   f"rotation {(r['deg'] + 180.0) % 360.0 - 180.0:+.1f} degrees, scale {r['scale']:.3f}, masked correlation {r['ncc']:.3f}",
            fitted_on="the whole section's density", transform={"matrix": _matrix(r, c0)},
            evidence={"coarse_ncc": round(float(r["coarse_ncc"]), 4), "fine_ncc": round(float(r["ncc"]), 4), "ratio": ratio,
                      "chance_ncc": round(chance, 4), "frame": r["frame"], "mirror": bool(r["mirror"]),
                      "rotation_deg": round(float((r["deg"] + 180.0) % 360.0 - 180.0), 2), "scale": round(float(r["scale"]), 4),
                      "coarse_um": COARSE_UM, "fine_um": FINE_UM, "points": int(len(pts))}))
    return out, {**info, "candidates": len(out)}
