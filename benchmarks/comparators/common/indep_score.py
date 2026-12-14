import argparse, glob, json, os, sys
import numpy as np
import pandas as pd
import tifffile
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geom as G

WIN = 160.0
NWIN = 60
MATCH_UM = 6.0
MIN_PAIRS = 15
DISPLACE_UM = 20.0
MIN_RATIO = 1.5
COVER_MARGIN_UM = 50.0
CMP = "<work>/comparators"


def polygon_centroids(group, x, y):
    order = np.argsort(group, kind="stable")
    g, x, y = group[order], x[order], y[order]
    starts = np.r_[0, np.flatnonzero(np.diff(g)) + 1]
    ends = np.r_[starts[1:], len(g)]
    nxt = np.arange(len(g)) + 1
    nxt[ends - 1] = starts
    cross = x * y[nxt] - x[nxt] * y
    area = np.add.reduceat(cross, starts) / 2.0
    cx = np.add.reduceat((x + x[nxt]) * cross, starts) / (6.0 * np.where(area == 0, 1.0, area))
    cy = np.add.reduceat((y + y[nxt]) * cross, starts) / (6.0 * np.where(area == 0, 1.0, area))
    n = (ends - starts).astype(float)
    degenerate = np.abs(area) < 1e-9
    cx = np.where(degenerate, np.add.reduceat(x, starts) / n, cx)
    cy = np.where(degenerate, np.add.reduceat(y, starts) / n, cy)
    return np.c_[cx, cy]


def nucleus_centroids(xdir):
    import pyarrow.parquet as pq
    path = f"{xdir}/nucleus_boundaries.parquet"
    names = pq.ParquetFile(path).schema.names
    keys = [c for c in ("cell_id", "label_id") if c in names]
    df = pd.read_parquet(path, columns=keys + ["vertex_x", "vertex_y"])
    group = df.groupby(keys, sort=False, observed=True).ngroup().to_numpy()
    return polygon_centroids(group, df["vertex_x"].to_numpy(float), df["vertex_y"].to_numpy(float))


def fit_affine(src, dst):
    A = np.c_[src, np.ones(len(src))]
    X, *_ = np.linalg.lstsq(A, dst, rcond=None)
    return X


class Transform:
    def __init__(self, X, src=None, dst=None, k=8, shift=(0.0, 0.0)):
        self.X = X
        self.shift = np.asarray(shift, float)
        self.tree = None
        if src is not None and dst is not None and len(src) > 200:
            res = dst - (np.c_[src, np.ones(len(src))] @ X)
            if np.percentile(np.hypot(res[:, 0], res[:, 1]), 95) > 0.5:
                self.tree, self.res, self.k = cKDTree(src), res, k

    def __call__(self, xy):
        out = np.c_[xy, np.ones(len(xy))] @ self.X
        if self.tree is not None:
            d, i = self.tree.query(xy, k=self.k)
            out = out + self.res[i].mean(axis=1)
        return out + self.shift


class Homography:
    def __init__(self, M, shift=(0.0, 0.0)):
        self.M = np.asarray(M, float)
        self.shift = np.asarray(shift, float)

    def __call__(self, xy):
        h = np.c_[xy, np.ones(len(xy))] @ self.M.T
        return h[:, :2] / h[:, 2:3] + self.shift


class Stored:
    def __init__(self, mapped, shift=(0.0, 0.0)):
        self.mapped, self.shift = np.asarray(mapped, float), np.asarray(shift, float)

    def __call__(self, xy):
        if len(xy) != len(self.mapped):
            raise ValueError("stored mapping covers a different point set")
        return self.mapped + self.shift


class ToolApplied:
    def __init__(self, tj, rdir, shift=(0.0, 0.0)):
        self.tj, self.rdir, self.shift = tj, rdir, np.asarray(shift, float)

    def __call__(self, xy):
        import subprocess, tempfile
        setting = self.rdir.rstrip("/").split("/")[-4]
        py = os.path.join(os.environ.get("TT", "<work>"), "venvs", "tt_pkg_" + (setting[1:] if setting.startswith("c") else "50f744c"), "bin", "python")
        helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools", "tissuetie", "apply_record.py")
        with tempfile.TemporaryDirectory() as d:
            np.save(d + "/in.npy", np.asarray(xy, float))
            subprocess.run([py, helper, self.tj, d + "/in.npy", d + "/out.npy"], check=True)
            return np.load(d + "/out.npy") + self.shift


def shipped_transform(inp):
    ref = inp["reference"]
    if ref["kind"] == "landmarks":
        lay, img = np.asarray(ref["layer_um"], float), np.asarray(ref["image_um"], float)
        M = G.umeyama(lay, img)
        M = np.asarray(M, float)
        X = np.vstack([M[:2, :2].T, M[:2, 2]])
        return Transform(X)
    z = np.load(ref["points_npz"])
    return Transform(fit_affine(z["layer_um"], z["image_um"]), z["layer_um"], z["image_um"])


def tissue_mask(inp):
    import cv2
    he = tifffile.imread(inp["he"])
    if he.ndim == 3:
        hsv = cv2.cvtColor(he[..., :3], cv2.COLOR_RGB2HSV)
        m = (hsv[..., 1] > 25) | (cv2.cvtColor(he[..., :3], cv2.COLOR_RGB2GRAY) < 215)
    else:
        m = he < np.percentile(he, 60)
    m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    return m.astype(bool), inp["he_px_um"]


def choose_windows(inp, shipped, nuclei):
    from scipy.cluster.vq import kmeans2
    mask, px = tissue_mask(inp)
    ext = inp["image_extent_um"]
    ii = np.cumsum(np.cumsum(np.pad(mask.astype(np.float64), ((1, 0), (1, 0))), 0), 1)
    tree = cKDTree(shipped(nuclei))
    cand = []
    nx, ny = int(ext[0] // WIN), int(ext[1] // WIN)
    for j in range(ny):
        for i in range(nx):
            x0, y0 = i * WIN, j * WIN
            c0, c1 = int(x0 / px[0]), int((x0 + WIN) / px[0])
            r0, r1 = int(y0 / px[1]), int((y0 + WIN) / px[1])
            c1, r1 = min(c1, mask.shape[1]), min(r1, mask.shape[0])
            area = max((c1 - c0) * (r1 - r0), 1)
            frac = (ii[r1, c1] - ii[r0, c1] - ii[r1, c0] + ii[r0, c0]) / area
            if frac < 0.6:
                continue
            if len(tree.query_ball_point([x0 + WIN / 2, y0 + WIN / 2], WIN / 2 + COVER_MARGIN_UM)) < 30:
                continue
            cand.append((i, j))
    if len(cand) <= NWIN:
        chosen = cand
    else:
        centres = np.asarray([(i * WIN + WIN / 2, j * WIN + WIN / 2) for i, j in cand])
        cent, _ = kmeans2(centres, NWIN, minit="++", seed=0)
        pick = sorted({int(np.argmin(np.hypot(*(centres - c).T))) for c in cent})
        chosen = [cand[k] for k in pick]
    return [{"id": f"w{i}_{j}", "x0": i * WIN, "y0": j * WIN} for i, j in chosen]


def frozen_windows(inp, shipped, nuclei, path):
    if os.path.exists(path):
        return json.load(open(path))["windows"]
    wins = choose_windows(inp, shipped, nuclei)
    json.dump({"window_um": WIN, "n_windows": len(wins), "rule": "lattice windows with tissue fraction >= 0.6 and >= 30 layer nuclei within half a window plus COVER_MARGIN_UM of the centre by the shipped placement, then spatial k-means (seed 0) into NWIN strata, the window nearest each stratum centre", "cover_margin_um": COVER_MARGIN_UM, "windows": wins}, open(path, "w"), indent=1)
    return wins


def open_native(path):
    t = tifffile.TiffFile(path)
    lv = t.series[0].levels[0]
    z = lv.aszarr()
    import zarr
    arr = zarr.open(z, mode="r")
    if isinstance(arr, zarr.Group):
        arr = arr["0"]
    return t, arr, lv.axes


def read_window(arr, axes, x0, y0, size, he_um):
    c0, r0 = int(round(x0 / he_um)), int(round(y0 / he_um))
    n = int(round(size / he_um))
    if axes.startswith("YX"):
        a = np.asarray(arr[r0:r0 + n, c0:c0 + n])
    else:
        a = np.asarray(arr[:, r0:r0 + n, c0:c0 + n])
        a = np.moveaxis(a, 0, -1)
    return a[..., :3], c0 * he_um, r0 * he_um


def label_centroids(lab, origin, scale):
    flat = lab.ravel()
    area = np.bincount(flat)
    rows, cols = np.indices(lab.shape)
    sr = np.bincount(flat, weights=(rows.ravel() + 0.5))
    sc = np.bincount(flat, weights=(cols.ravel() + 0.5))
    ids = np.flatnonzero(area[1:]) + 1
    return np.c_[origin[0] + sc[ids] / area[ids] * scale[0], origin[1] + sr[ids] / area[ids] * scale[1]]


def segment(inp, wins, out):
    ids = [w["id"] for w in wins]
    if os.path.exists(out):
        z = np.load(out, allow_pickle=True)
        if list(z["ids"]) == ids:
            return list(z["cents"])
    from instanseg import InstanSeg
    model = InstanSeg("brightfield_nuclei", image_reader="tiffslide", verbosity=0)
    nat = inp["native"]
    he_um = float(nat["he_native_um_per_px"])
    t, arr, axes = open_native(nat["he_native"])
    pad = 12.0
    cents = []
    for w in wins:
        xs, ys = max(w["x0"] - pad, 0.0), max(w["y0"] - pad, 0.0)
        img, ox, oy = read_window(arr, axes, xs, ys, WIN + 2 * pad, he_um)
        lab = model.eval_small_image(np.ascontiguousarray(img), he_um)
        if isinstance(lab, (tuple, list)):
            lab = lab[0]
        lab = lab.detach().cpu().numpy() if hasattr(lab, "detach") else np.asarray(lab)
        lab = np.squeeze(lab)
        if lab.ndim == 3:
            lab = lab[0]
        lab = lab.astype(np.int64)
        if lab.max() == 0:
            cents.append(np.zeros((0, 2)))
            continue
        scale = (img.shape[1] / lab.shape[1] * he_um, img.shape[0] / lab.shape[0] * he_um)
        cents.append(label_centroids(lab, (ox, oy), scale))
    t.close()
    packed = np.empty(len(cents), dtype=object)
    for k, c in enumerate(cents):
        packed[k] = c
    np.savez(out, ids=np.asarray(ids), cents=packed)
    return cents


def mutual_pairs(placed, seg, radius, with_positions=False):
    empty = (np.zeros((0, 2)), np.zeros((0, 2))) if with_positions else np.zeros((0, 2))
    if len(placed) == 0 or len(seg) == 0:
        return empty
    tp, ts = cKDTree(placed), cKDTree(seg)
    d1, i1 = ts.query(placed, distance_upper_bound=radius)
    d2, i2 = tp.query(seg, distance_upper_bound=radius)
    keep = [(a, b) for a, b in enumerate(i1) if b < len(seg) and i2[b] == a]
    if not keep:
        return empty
    a, b = np.array(keep).T
    if with_positions:
        return seg[b] - placed[a], seg[b]
    return seg[b] - placed[a]


ITERATIONS = 4
SCORER = "nuclei-consensus"
PREVIOUS_SCORER = "nuclei-median"
HALF_TOL_UM = 1.5
HALF_SHARE_FLOOR = 0.75
HALF_MIN_PAIRS = 8
NULL_RADII = (12.0, 16.0, 20.0, 24.0, 28.0, 32.0, 36.0, 40.0)
NULL_DIRECTIONS = 8
ALIAS_RATIO = 1.25
SELECT_MARGIN = max(NULL_RADII) + 2 * MATCH_UM + 20.0


def null_shifts():
    ang = np.arange(NULL_DIRECTIONS) * (2 * np.pi / NULL_DIRECTIONS)
    return np.asarray([(r * np.cos(a), r * np.sin(a)) for r in NULL_RADII for a in ang])


def inside(xy, lo, hi, pad=0.0):
    return (xy[:, 0] >= lo[0] - pad) & (xy[:, 0] < hi[0] + pad) & (xy[:, 1] >= lo[1] - pad) & (xy[:, 1] < hi[1] + pad)


def count_pairs(sel, shift, seg_in, lo, hi, positions=False):
    moved = sel + shift
    keep = moved[inside(moved, lo, hi, MATCH_UM)]
    n_in = int(inside(moved, lo, hi).sum())
    out = mutual_pairs(keep, seg_in, MATCH_UM, with_positions=positions)
    return out, n_in


def half_agreement(d, pos, moved_in, lo, hi):
    mid = (lo + hi) / 2
    worst, share_floor = 0.0, 1.0
    for axis in (0, 1):
        a, b = pos[:, axis] < mid[axis], pos[:, axis] >= mid[axis]
        na, nb = moved_in[:, axis] < mid[axis], moved_in[:, axis] >= mid[axis]
        sa, sb = a.sum() / max(na.sum(), 1), b.sum() / max(nb.sum(), 1)
        if max(sa, sb) > 0:
            share_floor = min(share_floor, min(sa, sb) / max(sa, sb))
        if a.sum() >= HALF_MIN_PAIRS and b.sum() >= HALF_MIN_PAIRS:
            worst = max(worst, float(np.hypot(*(np.median(d[a], axis=0) - np.median(d[b], axis=0)))))
    return worst, share_floor


def read_one(placed, lo, hi, seg_in):
    sel = placed[inside(placed, lo, hi, SELECT_MARGIN)]
    v = np.zeros(2)
    for _ in range(ITERATIONS):
        d, _n = count_pairs(sel, v, seg_in, lo, hi)
        if len(d) < MIN_PAIRS:
            break
        step = np.median(d, axis=0)
        v = v + step
        if np.hypot(*step) < 0.05:
            break
    (d, pos), n_in = count_pairs(sel, v, seg_in, lo, hi, positions=True)
    share = len(d) / max(n_in, 1)
    nulls = []
    for s in null_shifts():
        dd, nn = count_pairs(sel, v + s, seg_in, lo, hi)
        nulls.append((len(dd), len(dd) / max(nn, 1)))
    cardinal = [nulls[k][1] for k in range(len(nulls)) if NULL_RADII[k // NULL_DIRECTIONS] == DISPLACE_UM and (k % NULL_DIRECTIONS) % (NULL_DIRECTIONS // 4) == 0]
    ctrl = float(np.mean(cardinal))
    worst_null = max(x[1] for x in nulls)
    moved_in = (sel + v)[inside(sel + v, lo, hi)]
    spread, share_floor = half_agreement(d, pos, moved_in, lo, hi) if len(d) else (0.0, 0.0)
    enough = len(d) >= MIN_PAIRS
    ratio_ok = share >= MIN_RATIO * max(ctrl, 1e-9)
    unique_ok = share >= ALIAS_RATIO * max(worst_null, 1e-9)
    halves_ok = spread <= HALF_TOL_UM and share_floor >= HALF_SHARE_FLOOR
    return {"read": bool(enough and ratio_ok and unique_ok and halves_ok), "vector": v, "pairs": int(len(d)), "share": float(share),
            "null_share": ctrl, "worst_null_share": float(worst_null), "half_spread_um": float(spread), "half_share_floor": float(share_floor),
            "null_pairs": [int(x[0]) for x in nulls], "enough": bool(enough), "ratio_ok": bool(ratio_ok), "unique_ok": bool(unique_ok), "halves_ok": bool(halves_ok)}


def window_details(placed, wins, cents):
    out = []
    for (x0, y0), seg in zip(wins, cents):
        lo, hi = np.array([x0, y0]), np.array([x0 + WIN, y0 + WIN])
        seg = np.asarray(seg, float).reshape(-1, 2)
        seg_in = seg[inside(seg, lo, hi)] if len(seg) else seg
        out.append(read_one(placed, lo, hi, seg_in))
    return out


def window_reading(placed_tree, placed, wins, cents):
    det = window_details(placed, wins, cents)
    reads = np.asarray([r["read"] for r in det], bool)
    lens = np.asarray([float(np.hypot(*r["vector"])) if r["read"] else np.nan for r in det])
    return lens, reads


def tool_transform(rdir, tool, nuclei_n):
    res = json.load(open(f"{rdir}/result.json"))
    if res.get("status") != "ok":
        return None, res.get("status"), None
    lay = f"{rdir}/layer_raw.npy"
    mp = f"{rdir}/mapped.npy"
    ms = f"{rdir}/mapped_scoring.npy"
    if os.path.exists(ms) and len(np.load(ms, mmap_mode="r")) == nuclei_n:
        return Stored(np.load(ms)), "mapped_scoring.npy: the tool's own forward mapping of every nucleus", "exact"
    tj = glob.glob(f"{rdir}/project/sections/*/layer/transform.json")
    if tool == "tissuetie" and tj:
        doc = json.load(open(tj[0]))
        if doc.get("warp"):
            return ToolApplied(tj[0], rdir), "transform.json record applied by the tool's own transform function", "exact"
        if not doc.get("history", [{}])[-1].get("warp"):
            M = np.asarray(doc["matrix"], float)
            return Transform(np.vstack([M[:, :2].T, M[:, 2]])), "transform.json affine", "exact"
    if res.get("matrix_um") is not None and not os.path.exists(mp):
        M = np.asarray(res["matrix_um"], float)
        if M.shape == (3, 3) and np.abs(M[2] - [0, 0, 1]).max() > 1e-12:
            return Homography(M), "matrix_um applied as the full 3x3 homography", "exact"
        return Transform(np.vstack([M[:2, :2].T, M[:2, 2]])), "matrix_um affine", "exact"
    if os.path.exists(mp) and os.path.exists(lay):
        s, d = np.load(lay), np.load(mp)
        if len(s) >= 200:
            return Transform(fit_affine(s, d), s, d), f"sampled surrogate: affine fit of {len(s)} mapped points plus the mean residual of the 8 nearest", "surrogate"
    if tj:
        doc = json.load(open(tj[0]))
        if doc.get("warp") and tool == "tissuetie":
            return ToolApplied(tj[0], rdir), "transform.json record applied by the tool's own transform function", "exact"
        if not doc.get("history", [{}])[-1].get("warp"):
            M = np.asarray(doc["matrix"], float)
            return Transform(np.vstack([M[:, :2].T, M[:, 2]])), "transform.json affine", "exact"
    return None, "no transform available", None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--section")
    ap.add_argument("--inputs")
    ap.add_argument("--runs", nargs="+")
    ap.add_argument("--out")
    ap.add_argument("--shift_test", action="store_true")
    a = ap.parse_args()
    inp = json.load(open(a.inputs))
    nuclei = nucleus_centroids(inp["native"]["xenium_dir"])
    shipped = shipped_transform(inp)
    os.makedirs(a.out, exist_ok=True)
    wins = frozen_windows(inp, shipped, nuclei, f"{a.out}/{a.section}_windows.json")
    cents = segment(inp, wins, f"{a.out}/{a.section}_seg_consensus.npz")
    cents = [np.asarray(c, float).reshape(-1, 2) for c in cents]
    corner = [(w["x0"], w["y0"]) for w in wins]
    rows, per_window = [], []

    def score(label, T, note="", mapping="exact"):
        placed = T(nuclei)
        det = window_details(placed, corner, cents)
        reads = np.asarray([r["read"] for r in det], bool)
        lens = np.asarray([float(np.hypot(*r["vector"])) for r in det])
        v = lens[reads]
        rows.append({"section": a.section, "scorer": SCORER, "label": label, "note": note, "mapping": mapping, "n_windows": int(len(wins)), "n_read": int(reads.sum()),
                     "p50_um": float(np.percentile(v, 50)) if len(v) else None, "p90_um": float(np.percentile(v, 90)) if len(v) else None})
        for w, r in zip(wins, det):
            per_window.append({"section": a.section, "label": label, "window_id": w["id"], "read": r["read"], "vector_um": float(np.hypot(*r["vector"])), "pairs": r["pairs"], "share": round(r["share"], 4),
                               "null_share": round(r["null_share"], 4), "worst_null_share": round(r["worst_null_share"], 4), "half_spread_um": round(r["half_spread_um"], 3), "half_share_floor": round(r["half_share_floor"], 3),
                               "enough": r["enough"], "ratio_ok": r["ratio_ok"], "unique_ok": r["unique_ok"], "halves_ok": r["halves_ok"]})

    score("10x shipped", shipped, "shipped matrix or landmark fit", "exact" if shipped.tree is None else "surrogate")
    if a.shift_test:
        for dx, dy in ((5.0, 0.0), (0.0, 5.0)):
            sh = Transform(shipped.X, None, None, shift=(dx, dy))
            sh.tree, sh.res, sh.k = shipped.tree, getattr(shipped, "res", None), getattr(shipped, "k", 8)
            score(f"10x shipped shifted by ({dx:g}, {dy:g}) um", sh, "control")
    for pat in a.runs:
        for r in sorted(glob.glob(f"{pat}/{a.section}/result.json")):
            rdir = os.path.dirname(r)
            parts = rdir.split("/")
            tool, setting, start = parts[-5], parts[-4], parts[-3]
            T, how, mapping = tool_transform(rdir, tool, len(nuclei))
            if T is None:
                rows.append({"section": a.section, "scorer": SCORER, "label": f"{tool}/{setting}/{start}", "note": how, "mapping": None, "n_windows": int(len(wins)), "n_read": 0, "p50_um": None, "p90_um": None})
                continue
            score(f"{tool}/{setting}/{start}", T, how, mapping)
    json.dump(rows, open(f"{a.out}/{a.section}_indep.json", "w"), indent=1)
    pd.DataFrame(per_window).to_csv(f"{a.out}/{a.section}_windows.tsv", sep="\t", index=False)
    for r in rows:
        print(json.dumps(r))


if __name__ == "__main__":
    main()
