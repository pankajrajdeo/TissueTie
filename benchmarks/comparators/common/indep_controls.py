import argparse, importlib.util, json, sys
import numpy as np

WIN = 160.0
FIELD = 640.0


def load(path):
    spec = importlib.util.spec_from_file_location("scorer_under_test", path)
    m = importlib.util.module_from_spec(spec)
    sys.modules["scorer_under_test"] = m
    spec.loader.exec_module(m)
    return m


def tissue_points(rng, n_per_window=150, min_dist=5.0):
    n = int(n_per_window * (FIELD / WIN) ** 2)
    pts = []
    cell = min_dist
    grid = {}
    tries = 0
    while len(pts) < n and tries < n * 30:
        tries += 1
        p = rng.uniform(0, FIELD, 2)
        key = (int(p[0] // cell), int(p[1] // cell))
        ok = True
        for i in range(key[0] - 1, key[0] + 2):
            for j in range(key[1] - 1, key[1] + 2):
                for q in grid.get((i, j), ()):
                    if (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 < min_dist ** 2:
                        ok = False
                        break
                if not ok:
                    break
            if not ok:
                break
        if ok:
            pts.append(p)
            grid.setdefault(key, []).append(p)
    return np.asarray(pts)


def lattice(period, rng=None, jitter=0.0):
    k = np.arange(-4, int(FIELD / period) + 5)
    gx, gy = np.meshgrid(k * period, k * period)
    p = np.c_[gx.ravel(), gy.ravel()]
    if jitter:
        p = p + rng.normal(0, jitter, p.shape)
    return p


def segmentation(truth, rng, miss=0.15, spurious=0.10, jitter=0.4):
    keep = truth[rng.random(len(truth)) > miss]
    keep = keep + rng.normal(0, jitter, keep.shape)
    extra = rng.uniform(0, FIELD, (int(spurious * len(truth)), 2))
    return np.vstack([keep, extra])


def windows():
    return np.asarray([(x, y) for x in (160.0, 320.0) for y in (160.0, 320.0)])


def cut(seg, wins):
    out = []
    for x0, y0 in wins:
        m = (seg[:, 0] >= x0 - 12) & (seg[:, 0] < x0 + WIN + 12) & (seg[:, 1] >= y0 - 12) & (seg[:, 1] < y0 + WIN + 12)
        out.append(seg[m])
    return out


def read(S, placed, seg, wins):
    lens, reads = S.window_reading(None, placed, wins, cut(seg, wins))
    return lens, reads


def opposing(truth, d, axis, kind):
    out = truth.copy()
    c = truth[:, axis]
    if kind == "sign":
        out[:, 1 - axis] += d * np.sign(np.sin(2 * np.pi * c / WIN))
    else:
        out[:, axis] += d * np.sin(2 * np.pi * c / WIN) * 1.0
        out[:, axis] = out[:, axis]
    return out


def contraction(truth, d):
    out = truth.copy()
    ph = (truth + WIN / 2) % WIN - WIN / 2
    out += d * ph / (WIN / 2)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scorer", default=None)
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    S = load(a.scorer or __file__.replace("indep_controls.py", "indep_score.py"))
    wins = windows()
    results = []

    def record(name, expect, detail, passed):
        results.append({"control": name, "expected": expect, "observed": detail, "pass": bool(passed)})
        print(("PASS " if passed else "FAIL ") + name + " | expected " + expect + " | " + detail, flush=True)

    for seed in range(a.seeds):
        rng = np.random.default_rng(seed)
        truth = tissue_points(rng)
        seg = segmentation(truth, rng)
        tag = f"seed {seed}"

        lens, reads = read(S, truth, seg, wins)
        record(f"identity {tag}", "all windows read, vector under 0.3 um", f"{int(reads.sum())}/{len(wins)} read, max {np.nanmax(lens) if reads.any() else float('nan'):.2f} um",
               reads.all() and np.nanmax(lens) < 0.3)

        for dx, dy in ((0.35, -0.2), (-0.1, 0.45), (1.5, 0.0)):
            lens, reads = read(S, truth + np.array([-dx, -dy]), seg, wins)
            want = float(np.hypot(dx, dy))
            err = np.abs(lens[reads] - want) if reads.any() else np.array([np.inf])
            record(f"known shift ({dx:g}, {dy:g}) um {tag}", f"all windows read, vector {want:.2f} um within 0.15", f"{int(reads.sum())}/{len(wins)} read, max error {err.max():.2f} um",
                   reads.all() and err.max() < 0.15)

        for d in (4.0, 2.0):
            for axis in (0, 1):
                placed = opposing(truth, d, axis, "sign")
                lens, reads = read(S, placed, seg, wins)
                record(f"opposing halves +-{d:g} um along {'xy'[axis]} {tag}", "no window read", f"{int(reads.sum())}/{len(wins)} read" + (f", vectors {np.round(lens[reads], 2).tolist()}" if reads.any() else ""), not reads.any())
            placed = contraction(truth, d)
            lens, reads = read(S, placed, seg, wins)
            record(f"contraction +-{d:g} um inside the window {tag}", "no window read", f"{int(reads.sum())}/{len(wins)} read" + (f", vectors {np.round(lens[reads], 2).tolist()}" if reads.any() else ""), not reads.any())

        for period in (10.0, 15.0, 20.0, 30.0, 36.0, 40.0, 45.0):
            lat = lattice(period)
            seg_l = segmentation(lat, rng, miss=0.0, spurious=0.0, jitter=0.0)
            for label, placed in (("one period shift", lat + np.array([period, 0.0])), ("two periods diagonal", lat + np.array([2 * period, period])), ("identity", lat)):
                lens, reads = read(S, placed, seg_l, wins)
                record(f"perfect lattice period {period:g} um, {label}", "no window read", f"{int(reads.sum())}/{len(wins)} read", not reads.any())

    lat = lattice(20.0)
    seg_l = lat[(lat[:, 0] >= 160) & (lat[:, 0] < 320) & (lat[:, 1] >= 160) & (lat[:, 1] < 320)]
    lo, hi = np.array([160.0, 160.0]), np.array([320.0, 320.0])
    if hasattr(S, "read_one"):
        r = S.read_one(lat, lo, hi, seg_l)
        shifts = S.null_shifts()
        idx = [k for k, s in enumerate(shifts) if abs(np.hypot(*s) - 20.0) < 1e-9 and (abs(s[0]) < 1e-9 or abs(s[1]) < 1e-9)]
        counts = [r["null_pairs"][k] for k in idx]
        record("perfect grid at the window edge: pairs at every 20 um null", f"{r['pairs']} (the count at the true placement)", f"{counts}", all(c == r["pairs"] for c in counts) and r["pairs"] > 0)
    else:
        _edge_null_old(S, lat, seg_l, lo, hi, record)

    if hasattr(S, "polygon_centroids"):
        def ring(cx, closed):
            q = [(cx - 5, 5), (cx + 5, 5), (cx + 5, 15), (cx - 5, 15)]
            return q + [q[0]] if closed else q
        pts, grp = [], []
        for k, (cx, closed) in enumerate(((10, False), (90, True))):
            for q in ring(cx, closed):
                pts.append(q)
                grp.append(k)
        pts = np.asarray(pts, float)
        c = S.polygon_centroids(np.asarray(grp), pts[:, 0], pts[:, 1])
        record("open and closed square rings give centroids (10, 10) and (90, 10)", "[[10, 10], [90, 10]]", str(np.round(c, 6).tolist()), np.allclose(c, [[10, 10], [90, 10]]))
        L = np.asarray([(0, 0), (4, 0), (4, 1), (1, 1), (1, 4), (0, 4)], float)
        c = S.polygon_centroids(np.zeros(6, int), L[:, 0], L[:, 1])
        record("L-shaped polygon centroid is area-weighted, not the vertex mean", "(1.357143, 1.357143)", str(np.round(c, 6).tolist()), np.allclose(c, 19 / 14))
        lab = np.zeros((10, 10), int)
        lab[2:4, 2:6] = 1
        c = S.label_centroids(lab, (100.0, 200.0), (0.5, 0.25))
        record("label centroid uses pixel centres, the crop origin and each axis's scale", "(102.0, 200.75)", str(np.round(c, 6).tolist()), np.allclose(c, [[102.0, 200.75]]))
        H = np.asarray([[1, 0, 0], [0, 1, 0], [1e-3, 0, 1.0]])
        out = S.Homography(H)(np.asarray([[4000.0, 0.0]]))
        record("a projective row moves a point 4000 um from the origin", "800 um in x (4000/(1+4)), as the third row implies", str(np.round(out, 3).tolist()), np.allclose(out, [[800.0, 0.0]]))

    failed = [r for r in results if not r["pass"]]
    print(f"{len(results) - len(failed)} of {len(results)} controls pass; scorer {getattr(S, 'SCORER', getattr(S, 'PREVIOUS_SCORER', 'unnamed'))}")
    if a.out:
        json.dump({"scorer": getattr(S, "SCORER", "nuclei-median"), "results": results}, open(a.out, "w"), indent=1)
    sys.exit(1 if failed else 0)


def _edge_null_old(S, lat, seg_l, lo, hi, record):
    from scipy.spatial import cKDTree
    sel = lat[(lat[:, 0] >= lo[0] - 2 * S.MATCH_UM) & (lat[:, 0] < hi[0] + 2 * S.MATCH_UM) & (lat[:, 1] >= lo[1] - 2 * S.MATCH_UM) & (lat[:, 1] < hi[1] + 2 * S.MATCH_UM)]
    at0 = len(S.mutual_pairs(sel, seg_l, S.MATCH_UM))
    nulls = [len(S.mutual_pairs(sel + np.array(s), seg_l, S.MATCH_UM)) for s in ((20, 0), (-20, 0), (0, 20), (0, -20))]
    record("perfect grid at the window edge: pairs at every 20 um null (previous scorer's selection)", f"{at0} (the count at the true placement)", f"{nulls}", all(c == at0 for c in nulls))


if __name__ == "__main__":
    main()
