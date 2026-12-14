import json, os
import numpy as np

import common as C
import sections as S

TILE_UM = 1000.0
MIN_NUCLEI = 150


def adopted_matrix(ds, s):
    return np.array(C.load_json(S.transform_path(ds, s))["matrix_3x3"], float)


def select(ds, s, n_per_parity=8, seed=0):
    wd = S.workdir(ds, s)
    p = wd + "/windows.json"
    if os.path.exists(p):
        return C.load_json(p)
    base, (W, H) = C.pyramid_meta(ds, s)
    M = adopted_matrix(ds, s)
    nuc = np.load(wd + "/nuclei_um.npy").astype(np.float64)
    P = C.apply(M, nuc)
    tw = int(round(TILE_UM / base))
    ti = np.floor(P[:, 0] / tw).astype(int)
    tj = np.floor(P[:, 1] / tw).astype(int)
    keys, counts = np.unique(np.stack([ti, tj], 1), axis=0, return_counts=True)
    cand = [(int(k[0]), int(k[1]), int(c)) for k, c in zip(keys, counts) if c >= MIN_NUCLEI and k[0] >= 0 and k[1] >= 0 and (k[0] + 1) * tw <= W and (k[1] + 1) * tw <= H]
    rng = np.random.default_rng(seed)
    out = []
    for par in (0, 1):
        sub = sorted([c for c in cand if (c[0] + c[1]) % 2 == par], key=lambda c: -c[2])[: 3 * n_per_parity]
        rng.shuffle(sub)
        for c in sub[:n_per_parity]:
            out.append({"i": c[0], "j": c[1], "parity": par, "n_nuclei": c[2], "x0": c[0] * tw, "y0": c[1] * tw, "size_px": tw})
    res = {"dataset": ds, "section": s, "base_um_per_px": base, "tile_um": TILE_UM, "n_candidates": len(cand), "windows": out}
    json.dump(res, open(p, "w"), indent=1)
    return res
