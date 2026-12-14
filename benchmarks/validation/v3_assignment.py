import argparse, json, os
import numpy as np
import pandas as pd
import tifffile
import cv2
from scipy.spatial import cKDTree
import v3_common as C
import indep_score as I

EDGE_UM = 34.0
MAX_CELLS = 40000
TILE = 4096


def contrast_map(he_path, base_um):
    t = tifffile.TiffFile(he_path)
    levels = t.series[0].levels
    k, _ = C.nearest_level([lv.shape for lv in levels], base_um)
    lv = levels[k]
    img = lv.asarray()
    h, w = img.shape[:2]
    h0, w0 = levels[0].shape[:2]
    py, px = base_um * h0 / h, base_um * w0 / w
    ker, r = C.disc_ring_kernel((px + py) / 2)
    out = np.zeros((h, w), np.float16)
    for r0 in range(0, h, TILE):
        for c0 in range(0, w, TILE):
            a0, b0 = max(r0 - r, 0), max(c0 - r, 0)
            a1, b1 = min(r0 + TILE + r, h), min(c0 + TILE + r, w)
            hh = C.hematoxylin_od(img[a0:a1, b0:b1])
            f = cv2.filter2D(hh, -1, ker, borderType=cv2.BORDER_REPLICATE)
            out[r0:min(r0 + TILE, h), c0:min(c0 + TILE, w)] = f[r0 - a0:r0 - a0 + min(TILE, h - r0), c0 - b0:c0 - b0 + min(TILE, w - c0)]
    t.close()
    return out, px, py, k


def sample(cmap, xy, px, py):
    return C.bilinear(cmap, xy[:, 0] / px - 0.5, xy[:, 1] / py - 0.5)


def assignment(sid, placed, wins, segs, dirs):
    prepared = []
    for (x0, y0), seg in zip(wins, segs):
        lo, hi = np.array([x0, y0]), np.array([x0 + I.WIN, y0 + I.WIN])
        S = placed[I.inside(placed, lo, hi, EDGE_UM + 6.0)]
        seg_in = seg[I.inside(seg, lo, hi)] if len(seg) else seg
        interior = np.all((S >= lo + EDGE_UM) & (S < hi - EDGE_UM), axis=1)
        if interior.sum() == 0:
            continue
        spacing = cKDTree(S).query(S[interior], k=2)[0][:, 1]
        prepared.append((lo, hi, S, seg_in, interior, spacing))

    def matches(S, lo, hi, seg_in, t):
        moved = S + t
        keep = np.flatnonzero(I.inside(moved, lo, hi, C.MATCH_UM))
        full = -np.ones(len(S), np.int64)
        full[keep] = C.mutual_index(moved[keep], seg_in, C.MATCH_UM)
        return full

    base = [matches(S, lo, hi, seg_in, np.zeros(2))[interior] for lo, hi, S, seg_in, interior, _ in prepared]
    den = int(sum((m >= 0).sum() for m in base))
    spacing = float(np.median(np.concatenate([p[5] for p in prepared]))) if prepared else float("nan")
    rows = []
    for d in C.D_ASSIGN:
        same, anym = [], []
        for u in (dirs if d > 0 else dirs[:1]):
            t = u * d
            s_n, a_n = 0, 0
            for (lo, hi, S, seg_in, interior, _), m0 in zip(prepared, base):
                mt = matches(S, lo, hi, seg_in, t)[interior]
                has = m0 >= 0
                s_n += int(((mt == m0) & has).sum())
                a_n += int(((mt >= 0) & has).sum())
            same.append(s_n / max(den, 1))
            anym.append(a_n / max(den, 1))
        rows.append({"section": sid, "d_um": d, "share_same_nucleus": float(np.mean(same)), "share_any_match": float(np.mean(anym)), "median_nn_spacing_um": spacing, "n_cells": den})
    return rows


def window_match_share(placed, wins, segs):
    inside_n, matched_n = 0, 0
    for (x0, y0), seg in zip(wins, segs):
        lo, hi = np.array([x0, y0]), np.array([x0 + I.WIN, y0 + I.WIN])
        keep = placed[I.inside(placed, lo, hi, C.MATCH_UM)]
        if len(keep) == 0:
            continue
        seg_in = seg[I.inside(seg, lo, hi)] if len(seg) else seg
        m = C.mutual_index(keep, seg_in, C.MATCH_UM)
        core = I.inside(keep, lo, hi)
        inside_n += int(core.sum())
        matched_n += int(((m >= 0) & core).sum())
    return matched_n / max(inside_n, 1), inside_n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--section", required=True)
    a = ap.parse_args()
    sid = a.section
    inp = json.load(open(C.inputs_path(sid)))
    wj = json.load(open(f"{C.CMP}/work/indep_final/{sid}_windows.json"))["windows"]
    z = np.load(f"{C.CMP}/work/indep_final/{sid}_seg_consensus.npz", allow_pickle=True)
    assert list(z["ids"]) == [w["id"] for w in wj]
    segs = [np.asarray(c, float).reshape(-1, 2) for c in z["cents"]]
    wins = [(w["x0"], w["y0"]) for w in wj]
    placed0 = np.load(f"{C.V23}/placed/{sid}_tissuetie.npy")
    dirs = C.directions(sid, 4)
    out = f"{C.V23}/out_v3"
    os.makedirs(out, exist_ok=True)

    arows = assignment(sid, placed0, wins, segs, dirs)
    pd.DataFrame(arows).to_csv(f"{out}/{sid}_assignment.tsv", sep="\t", index=False)
    print("assignment done", arows[0]["n_cells"], flush=True)

    cmap, px, py, level = contrast_map(inp["native"]["he_native"], float(inp["native"]["he_native_um_per_px"]))
    print("contrast map", cmap.shape, px, py, level, flush=True)
    rng = np.random.default_rng(0)
    n_all = len(placed0)
    pick = np.sort(rng.choice(n_all, min(MAX_CELLS, n_all), replace=False))
    base = placed0[pick]
    mean0 = float(sample(cmap, base, px, py).mean())
    crows = []
    for d in C.D_CONTRAST:
        vals = [float(sample(cmap, base + u * d, px, py).mean()) for u in (dirs if d > 0 else dirs[:1])]
        c = float(np.mean(vals))
        crows.append({"section": sid, "d_um": d, "contrast": c, "contrast_relative_to_zero": c / mean0})
    pd.DataFrame(crows).to_csv(f"{out}/{sid}_contrast.tsv", sep="\t", index=False)

    prow = []
    for name in ("explorer", "tissuetie", "histoalign"):
        f = f"{C.V23}/placed/{sid}_{name}.npy"
        if not os.path.exists(f):
            continue
        pl = np.load(f)
        share, n_in = window_match_share(pl, wins, segs)
        prow.append({"section": sid, "placement": name, "nuclear_contrast": float(sample(cmap, pl[pick], px, py).mean()), "share_cells_matched_within_4um": share, "n_cells": int(len(pick)), "n_cells_in_windows": n_in})
    pd.DataFrame(prow).to_csv(f"{out}/{sid}_placements.tsv", sep="\t", index=False)
    json.dump({"section": sid, "level": int(level), "um_per_px_x": px, "um_per_px_y": py, "n_cells_contrast": int(len(pick)), "n_nuclei": int(n_all), "he_native_um_per_px": inp["native"]["he_native_um_per_px"]}, open(f"{out}/{sid}_image.json", "w"))


if __name__ == "__main__":
    main()
