import numpy as np
from scipy.spatial import cKDTree

import common as C

MARGIN_UM = 10.0
NULL_SHIFT_UM = 25.0
NULL_ANGLES = (17.0, 107.0, 197.0, 287.0)
SQUARE_UM = 200.0
HA_MAX_UM = 3.0
HA_NULL_SHIFT_UM = 12.0
HA_MIN_MATCHES = 30
HA_MIN_RATIO = 1.33


def inside(xy, region):
    x0, y0, x1, y1 = region
    return (xy[:, 0] >= x0) & (xy[:, 0] < x1) & (xy[:, 1] >= y0) & (xy[:, 1] < y1)


def mutual_pairs(X, D, gate):
    if len(X) == 0 or len(D) == 0:
        return np.zeros(0, int), np.zeros(0, int), np.zeros(0)
    tD, tX = cKDTree(D), cKDTree(X)
    dxd, ixd = tD.query(X)
    _, idx = tX.query(D)
    i = np.arange(len(X))
    ok = (idx[ixd] == i) & (dxd <= gate)
    return i[ok], ixd[ok], dxd[ok]


def window_stats(X, D, region):
    x0, y0, x1, y1 = region
    inner = (x0 + MARGIN_UM, y0 + MARGIN_UM, x1 - MARGIN_UM, y1 - MARGIN_UM)
    Xi = X[inside(X, inner)]
    Di = D[inside(D, inner)]
    out = {"n_x": len(Xi), "n_d": len(Di), "x": Xi}
    if len(Xi) < 50 or len(Di) < 50:
        out["ok"] = False
        return out
    out["ok"] = True
    t = cKDTree(Di)
    out["nn_d"] = t.query(Xi)[0]
    nd = []
    for a in NULL_ANGLES:
        th = np.radians(a)
        sh = np.array([np.cos(th), np.sin(th)]) * NULL_SHIFT_UM
        nd.append(t.query(Xi + sh)[0])
    out["null_d"] = np.concatenate(nd)
    tx = cKDTree(Xi)
    out["det_to_x"] = tx.query(Di)[0]
    ix, idd, dd = mutual_pairs(Xi, Di, C.GATE_UM)
    out["mut_d"] = dd
    out["mut_vec"] = Di[idd] - Xi[ix]
    out["mut_pos"] = Xi[ix]
    sq = []
    nsq = int(np.ceil((x1 - x0) / SQUARE_UM))
    ix3, id3, d3 = mutual_pairs(Xi, Di, HA_MAX_UM)
    for gx in range(nsq):
        for gy in range(nsq):
            r = (x0 + gx * SQUARE_UM, y0 + gy * SQUARE_UM, x0 + (gx + 1) * SQUARE_UM, y0 + (gy + 1) * SQUARE_UM)
            sx = inside(Xi, r)
            if sx.sum() < HA_MIN_MATCHES:
                continue
            sel = sx[ix3]
            if sel.sum() < HA_MIN_MATCHES:
                continue
            vec = Di[id3[sel]] - Xi[ix3[sel]]
            raw = float(np.linalg.norm(np.median(vec, axis=0)))
            Dm = Di
            cnt = []
            for ang in (45, 135, 225, 315):
                th = np.radians(ang)
                sh = np.array([np.cos(th), np.sin(th)]) * HA_NULL_SHIFT_UM
                a, b, c = mutual_pairs(Xi[sx] + sh, Dm, HA_MAX_UM)
                cnt.append(len(a))
            ratio = sel.sum() / max(np.mean(cnt), 1e-9)
            err = raw if ratio >= HA_MIN_RATIO else max(raw, HA_MAX_UM)
            sq.append((raw, err, ratio, int(sel.sum())))
    out["squares"] = sq
    return out


def aggregate(stats):
    stats = [s for s in stats if s.get("ok")]
    if not stats:
        return None
    nn = np.concatenate([s["nn_d"] for s in stats])
    nd = np.concatenate([s["null_d"] for s in stats])
    mut = np.concatenate([s["mut_d"] for s in stats])
    det2x = np.concatenate([s["det_to_x"] for s in stats])
    vec = np.concatenate([s["mut_vec"] for s in stats])
    pos = np.concatenate([s["mut_pos"] for s in stats])
    m8, nm8 = nn <= C.GATE_UM, nd <= C.GATE_UM
    out = {"n_windows": len(stats), "n_points": int(len(nn)), "n_x": int(sum(s["n_x"] for s in stats)), "n_det": int(sum(s["n_d"] for s in stats)),
           "median_nn_um": float(np.median(nn)), "null_median_nn_um": float(np.median(nd)),
           "matched_share_8um": float(m8.mean()), "null_matched_share_8um": float(nm8.mean()),
           "p50_matched_8um": float(np.median(nn[m8])) if m8.any() else None, "p90_matched_8um": float(np.percentile(nn[m8], 90)) if m8.any() else None,
           "matched_share_28um": float((nn <= C.WIDE_GATE_UM).mean()), "null_matched_share_28um": float((nd <= C.WIDE_GATE_UM).mean()),
           "share_matched_within_3um": float((nn <= 3).mean()), "share_matched_within_5um": float((nn <= 5).mean()),
           "mutual_pairs": int(len(mut)), "mutual_share_of_x": float(len(mut) / len(nn)),
           "mutual_p50_um": float(np.median(mut)) if len(mut) else None, "mutual_p90_um": float(np.percentile(mut, 90)) if len(mut) else None,
           "det_precision_8um": float((det2x <= C.GATE_UM).mean()), "density_ratio_det_over_x": float(sum(s["n_d"] for s in stats) / max(1, sum(s["n_x"] for s in stats)))}
    out["excess_8um"] = out["matched_share_8um"] - out["null_matched_share_8um"]
    out["excess_28um"] = out["matched_share_28um"] - out["null_matched_share_28um"]
    sq = [q for s in stats for q in s["squares"]]
    if sq:
        out["ha_n_squares"] = len(sq)
        out["ha_median_offset_um"] = float(np.median([q[1] for q in sq]))
        out["ha_median_raw_offset_um"] = float(np.median([q[0] for q in sq]))
        out["ha_share_chance_squares"] = float(np.mean([q[2] < HA_MIN_RATIO for q in sq]))
    if len(mut):
        cell = np.floor(pos / SQUARE_UM).astype(int)
        keys, inv = np.unique(cell, axis=0, return_inverse=True)
        res = np.zeros(len(vec))
        for k in range(len(keys)):
            sel = inv.ravel() == k
            res[sel] = np.linalg.norm(vec[sel] - np.median(vec[sel], axis=0), axis=1) if sel.sum() >= 10 else np.nan
        res = res[~np.isnan(res)]
        if len(res):
            out["mutual_p90_after_square_offset_um"] = float(np.percentile(res, 90))
            out["mutual_p50_after_square_offset_um"] = float(np.median(res))
    return out
