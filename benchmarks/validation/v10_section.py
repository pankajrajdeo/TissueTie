import argparse
import glob
import gzip
import hashlib
import json
import math
import os
import shutil
import sys
import time
import zipfile

import numpy as np

TT = "<work>"
CMP = TT + "/comparators"
V10 = TT + "/validation/V10"
HELD = "<benchmark_archive>/heldout/sets"
LUNG = "<benchmark_archive>/LungMAP/H&E/public_10x_lung_paired/sets"
WEIGHTS = "<work>/LungChat/.models/h_optimus_0/c0891d98f28e4c6554bae192a6ddd71751e0c03b"
REVISION = "c0891d98f28e4c6554bae192a6ddd71751e0c03b"
MEAN = (0.707223, 0.578729, 0.703617)
STD = (0.211883, 0.230117, 0.177517)
SHIFTS = [2, 5, 10, 30]
CONDITIONS = ["vendor", "tt_A", "histoalign"] + [f"tt_A_shift{d}" for d in SHIFTS]
SCALES = {"tile": 112.0, "cell": 56.0}
SCALE_NAMES = list(SCALES)
OUT_PX = 224
NGENES = 50
ALPHAS = [1.0, 10.0, 100.0, 1000.0, 10000.0, 100000.0, 1000000.0]
OUTER, INNER, BLOCK_UM = 5, 4, 500.0
AFFINE_TOLERANCE_UM = 0.5
PROJECTIVE_TOLERANCE = 1e-12


def h64(*parts):
    return int.from_bytes(hashlib.sha256("|".join(map(str, parts)).encode()).digest()[:8], "big")


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def to3(M):
    M = np.asarray(M, float)
    return M if M.shape == (3, 3) else np.vstack([M, [0, 0, 1]])


def apply(M, xy):
    M = to3(M)
    h = np.c_[xy, np.ones(len(xy))] @ M.T
    return h[:, :2] / h[:, 2:3]


def shift_matrix(t):
    C = np.eye(3)
    C[:2, 2] = t
    return C


def fit_affine(src, dst):
    A = np.c_[src, np.ones(len(src))]
    X, *_ = np.linalg.lstsq(A, dst, rcond=None)
    M = np.eye(3)
    M[:2, :2] = X[:2].T
    M[:2, 2] = X[2]
    return M


def vendor_matrix(nat):
    csvs = glob.glob(f"{nat['xenium_dir']}/*imagealignment.csv")
    if not csvs:
        return None
    try:
        G = np.loadtxt(csvs[0], delimiter=",")
        G = to3(G) if G.shape in ((2, 3), (3, 3)) else None
    except ValueError:
        G = None
    if G is None:
        return None
    he, mol = float(nat["he_native_um_per_px"]), float(nat["dapi_native_um_per_px"])
    return np.diag([he, he, 1.0]) @ np.linalg.inv(G) @ np.diag([1 / mol, 1 / mol, 1.0])


def histoalign_matrix(rdir, res, layer):
    M = res.get("matrix_um")
    if M is not None:
        M = np.asarray(M, float)
        if float(max(abs(M[2, 0]), abs(M[2, 1]))) > PROJECTIVE_TOLERANCE:
            return None, "the stored matrix is a homography"
        return to3(M), "matrix_um"
    for name in ("mapped_aux.npy", "mapped.npy"):
        f = f"{rdir}/{name}"
        if os.path.exists(f):
            tgt = np.load(f)
            if len(tgt) != len(layer):
                continue
            A = fit_affine(layer, tgt)
            if float(np.hypot(*(apply(A, layer) - tgt).T).max()) > AFFINE_TOLERANCE_UM:
                return None, "the stored mapping is not affine"
            return A, name
    return None, "no stored matrix"


def placements(sid, set_name):
    ha_dir = f"{CMP}/work/runs/{set_name}/histoalign/default/A/none/{sid}"
    tt_dir = f"{CMP}/work/runs/{set_name}/tissuetie/c936bc65f/A/none/{sid}"
    inp = json.load(open(ha_dir + "/inputs_run.json"))
    nat = inp["native"]
    layer = np.load(ha_dir + "/layer_raw.npy")
    out, why = {}, {}
    Mv = vendor_matrix(nat)
    if Mv is None:
        why["vendor"] = "no readable alignment csv"
    else:
        out["vendor"] = Mv
    tdoc = json.load(open(glob.glob(f"{tt_dir}/project/sections/*/layer/transform.json")[0]))
    Mt = to3(np.asarray(tdoc["matrix"], float).reshape(-1, 3)[:2])
    out["tt_A"] = Mt
    th = 2 * math.pi * h64(sid) / 2 ** 64
    for d in SHIFTS:
        out[f"tt_A_shift{d}"] = shift_matrix([d * math.cos(th), d * math.sin(th)]) @ Mt
    res = json.load(open(ha_dir + "/result.json"))
    if res.get("status") == "ok":
        Mh, how = histoalign_matrix(ha_dir, res, layer)
        if Mh is None:
            why["histoalign"] = how
        else:
            out["histoalign"] = Mh
    else:
        why["histoalign"] = f"stored status {res.get('status')}"
    return nat, out, why


def expression_member(sid, table):
    for ln in open(table):
        p = ln.rstrip("\n").split("\t")
        if p and p[0] == sid:
            return p[1]
    return None


def load_targets(sid, zip_path, work, held=HELD):
    import h5py
    import pandas as pd
    import scipy.sparse as sp

    cells = pd.read_parquet(f"{held}/{sid}/cells.parquet", columns=["cell_id", "x_centroid", "y_centroid"])
    cells["cell_id"] = cells["cell_id"].map(lambda v: v.decode() if isinstance(v, bytes) else str(v))
    os.makedirs(work, exist_ok=True)
    loose = zip_path.endswith(".h5")
    if loose:
        f = zip_path
    else:
        with zipfile.ZipFile(zip_path) as z:
            z.extract("cell_feature_matrix.h5", work)
        f = f"{work}/cell_feature_matrix.h5"
    with h5py.File(f, "r") as h:
        m = h["matrix"]
        barcodes = m["barcodes"][:].astype(str)
        X = sp.csc_matrix((m["data"][:], m["indices"][:], m["indptr"][:]), shape=tuple(m["shape"][:]))
        names = m["features/name"][:].astype(str)
        ftype = m["features/feature_type"][:].astype(str)
    if not loose:
        os.remove(f)
    gene = np.flatnonzero(ftype == "Gene Expression")
    X = X[gene].tocsc()
    names = names[gene]
    pos = {b: i for i, b in enumerate(barcodes)}
    col = np.array([pos.get(c, -1) for c in cells.cell_id])
    missing = int((col < 0).sum())
    total = np.zeros(len(cells))
    ok = col >= 0
    total[ok] = np.asarray(X.sum(0)).ravel()[col[ok]]
    return cells, X, col, total, names, missing, len(barcodes)


def sample_and_targets(sid, cells, X, col, total, names, ncells):
    pool = np.flatnonzero((col >= 0) & (total > 0))
    rng = np.random.default_rng(h64("v10", sid) % 2 ** 32)
    idx = np.sort(rng.choice(pool, size=min(ncells, len(pool)), replace=False))
    sub = X[:, col[idx]].T.tocsr().astype(np.float64)
    sub = sub.multiply(1e4 / total[idx][:, None]).tocsr()
    sub.data = np.log1p(sub.data)
    Yall = sub.toarray().astype(np.float32)
    var = Yall.var(0)
    top = np.argsort(-var, kind="stable")[:NGENES]
    return idx, len(pool), Yall[:, top], names[top], var[top]


class Reader:
    def __init__(self, path, max_tiles=40):
        import tifffile
        import zarr

        self.store = tifffile.imread(path, aszarr=True, series=0, level=0)
        self.a = zarr.open(self.store, mode="r")
        self.h, self.w = self.a.shape[0], self.a.shape[1]
        self.th, self.tw = self.a.chunks[0], self.a.chunks[1]
        self.cache, self.order, self.max = {}, [], max_tiles

    def tile(self, ty, tx):
        k = (ty, tx)
        t = self.cache.get(k)
        if t is None:
            t = np.asarray(self.a[ty * self.th:min((ty + 1) * self.th, self.h), tx * self.tw:min((tx + 1) * self.tw, self.w)])
            if len(self.order) >= self.max:
                del self.cache[self.order.pop(0)]
            self.cache[k] = t
            self.order.append(k)
        return t

    def window(self, x0, y0, n):
        canvas = np.full((n, n, 3), 255, np.uint8)
        xa, ya, xb, yb = max(x0, 0), max(y0, 0), min(x0 + n, self.w), min(y0 + n, self.h)
        if xb > xa and yb > ya:
            for ty in range(ya // self.th, (yb - 1) // self.th + 1):
                for tx in range(xa // self.tw, (xb - 1) // self.tw + 1):
                    t = self.tile(ty, tx)
                    ty0, tx0 = ty * self.th, tx * self.tw
                    sy0, sy1 = max(ya, ty0), min(yb, ty0 + t.shape[0])
                    sx0, sx1 = max(xa, tx0), min(xb, tx0 + t.shape[1])
                    canvas[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = t[sy0 - ty0:sy1 - ty0, sx0 - tx0:sx1 - tx0]
        return canvas

    def outside(self, x0, y0, n):
        return x0 < 0 or y0 < 0 or x0 + n > self.w or y0 + n > self.h


def resize(img):
    from PIL import Image

    return np.asarray(Image.fromarray(img).resize((OUT_PX, OUT_PX), Image.Resampling.BICUBIC))


class Crops:
    def __init__(self, path, centres_px, n_native):
        self.path, self.centres, self.n = path, centres_px, n_native
        self.reader = None

    def __len__(self):
        return len(self.centres)

    def __getitem__(self, i):
        if self.reader is None:
            self.reader = Reader(self.path)
        r = self.reader
        n1, n2 = self.n["tile"], self.n["cell"]
        C = self.centres.shape[1]
        imgs = np.zeros((C, 2, OUT_PX, OUT_PX, 3), np.uint8)
        flags = np.zeros((C, 2), bool)
        for c in range(C):
            cx, cy = int(round(self.centres[i, c, 0])), int(round(self.centres[i, c, 1]))
            x1, y1 = cx - n1 // 2, cy - n1 // 2
            x2, y2 = cx - n2 // 2, cy - n2 // 2
            big = r.window(x1, y1, n1)
            imgs[c, 0] = resize(big)
            imgs[c, 1] = resize(big[y2 - y1:y2 - y1 + n2, x2 - x1:x2 - x1 + n2])
            flags[c, 0] = r.outside(x1, y1, n1)
            flags[c, 1] = r.outside(x2, y2, n2)
        return imgs, flags


def load_encoder(device):
    import timm
    import torch

    m = timm.create_model(f"local-dir:{WEIGHTS}", pretrained=True, init_values=1e-5, dynamic_img_size=False)
    return m.to(device).eval(), torch


def embed(path, centres_px, n_native, order, device, workers, batch_cells=16):
    model, torch = load_encoder(device)
    ds = Crops(path, centres_px[order], n_native)
    loader = torch.utils.data.DataLoader(ds, batch_size=batch_cells, shuffle=False, num_workers=workers, prefetch_factor=4 if workers else None)
    C = centres_px.shape[1]
    emb = np.zeros((len(order), C, 2, 1536), np.float16)
    flags = np.zeros((len(order), C, 2), bool)
    mean = torch.tensor(MEAN, device=device).view(1, 3, 1, 1)
    std = torch.tensor(STD, device=device).view(1, 3, 1, 1)
    pos, t0, done = 0, time.time(), 0
    with torch.inference_mode():
        for imgs, fl in loader:
            b = imgs.shape[0]
            x = imgs.reshape(-1, OUT_PX, OUT_PX, 3).to(device, non_blocking=True).permute(0, 3, 1, 2).float() / 255.0
            x = (x - mean) / std
            outs = []
            for s in range(0, x.shape[0], 256):
                with torch.autocast(device_type="cuda", dtype=torch.float16):
                    outs.append(model(x[s:s + 256]).float().cpu())
            e = torch.cat(outs).reshape(b, C, 2, -1).numpy()
            emb[pos:pos + b] = e.astype(np.float16)
            flags[pos:pos + b] = fl.numpy()
            pos += b
            done += b
            if (done // batch_cells) % 40 == 0:
                log(f"embedded {done}/{len(order)} cells, {done * C * 2 / (time.time() - t0):.0f} crops/s")
    out_e = np.zeros_like(emb)
    out_f = np.zeros_like(flags)
    out_e[order] = emb
    out_f[order] = flags
    return out_e, out_f


def solve(Xtr, Ytr):
    mu, sd = Xtr.mean(0), Xtr.std(0) + 1e-6
    Z = (Xtr - mu) / sd
    ym = Ytr.mean(0)
    w, V = np.linalg.eigh(Z.T @ Z)
    VtXY = V.T @ (Z.T @ (Ytr - ym))
    return mu, sd, ym, w, V, VtXY


def predict(model, Xte, alpha):
    mu, sd, ym, w, V, VtXY = model
    W = V @ (VtXY / (w + alpha)[:, None])
    return ((Xte - mu) / sd) @ W + ym


def pearson(P, Y):
    Pc, Yc = P - P.mean(0), Y - Y.mean(0)
    den = np.sqrt((Pc ** 2).sum(0) * (Yc ** 2).sum(0))
    r = np.where(den > 0, (Pc * Yc).sum(0) / np.where(den > 0, den, 1), 0.0)
    return r, int((den == 0).sum())


def block_folds(sid, x, y):
    bx, by = np.floor(x / BLOCK_UM).astype(int), np.floor(y / BLOCK_UM).astype(int)
    outer = np.array([h64(sid, "fold", a, b) % OUTER for a, b in zip(bx, by)])
    inner = {k: np.array([h64(sid, "inner", k, a, b) % INNER for a, b in zip(bx, by)]) for k in range(OUTER)}
    return bx, by, outer, inner


def ridge_blocks(X, Y, outer, inner):
    X = X.astype(np.float64)
    Y = Y.astype(np.float64)
    pred = np.full(Y.shape, np.nan)
    chosen = []
    for k in range(OUTER):
        te = outer == k
        tr = ~te
        if te.sum() == 0 or tr.sum() < 20:
            chosen.append(None)
            continue
        Xtr, Ytr, itr = X[tr], Y[tr], inner[k][tr]
        P = [np.full(Ytr.shape, np.nan) for _ in ALPHAS]
        for j in range(INNER):
            a, b = itr != j, itr == j
            if b.sum() < 2 or a.sum() < 20:
                continue
            m = solve(Xtr[a], Ytr[a])
            for ai, al in enumerate(ALPHAS):
                P[ai][b] = predict(m, Xtr[b], al)
        have = ~np.isnan(P[0][:, 0])
        if have.sum() >= 2:
            scores = [float(np.mean(pearson(P[ai][have], Ytr[have])[0])) for ai in range(len(ALPHAS))]
            best = int(np.argmax(scores))
        else:
            best = ALPHAS.index(1000.0)
        chosen.append(ALPHAS[best])
        pred[te] = predict(solve(Xtr, Ytr), X[te], ALPHAS[best])
    ok = ~np.isnan(pred[:, 0])
    r, const = pearson(pred[ok], Y[ok])
    return r, const, chosen, int(ok.sum())


def write_tsv(path, header, rows, gz=False):
    op = gzip.open if gz else open
    with op(path, "wt") as f:
        f.write("\t".join(header) + "\n")
        for r in rows:
            f.write("\t".join("" if v is None else (f"{v:.6g}" if isinstance(v, float) else str(v)) for v in r) + "\n")


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--section", required=True)
    ap.add_argument("--sections", required=True)
    ap.add_argument("--expression", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ncells", type=int, default=10000)
    ap.add_argument("--only", default=None)
    ap.add_argument("--workers", type=int, default=7)
    ap.add_argument("--keep_embeddings", action="store_true")
    a = ap.parse_args()
    rows = [ln.rstrip("\n").split("\t") for ln in open(a.sections) if ln.strip()]
    sid, set_name = next(r for r in rows if r[0] == a.section)[:2]
    out = f"{a.out}/{sid}"
    work = f"{V10}/work/{sid}"
    os.makedirs(out, exist_ok=True)
    os.makedirs(work, exist_ok=True)
    member = expression_member(sid, a.expression)
    if member is None:
        json.dump({"section": sid, "status": "no_targets", "reason": "no gene-by-cell matrix for this section is on the archive; none is fetched without the owner's yes"}, open(f"{out}/status.json", "w"))
        log(sid, "no_targets")
        shutil.rmtree(work, ignore_errors=True)
        return
    t_start = time.time()
    nat, mats, why = placements(sid, set_name)
    he_um = float(nat["he_native_um_per_px"])
    conds = [c for c in CONDITIONS if c in mats and (a.only is None or c in a.only.split(","))]
    cells, X, col, total, names, missing, n_bar = load_targets(sid, member, work)
    idx, pool, Y, genes, gvar = sample_and_targets(sid, cells, X, col, total, names, a.ncells)
    layer = cells[["x_centroid", "y_centroid"]].to_numpy(float)[idx]
    cid = cells.cell_id.to_numpy()[idx]
    log(sid, f"cells in table {len(cells)}, barcodes {n_bar}, table cells without a column {missing}, pool {pool}, sampled {len(idx)}, genes {len(names)}, conditions {conds}, skipped {why}")
    mapped = {c: apply(mats[c], layer) for c in conds}
    ref = mapped.get("vendor")
    disp = {c: (None, None) if ref is None else (float(np.percentile(np.hypot(*(mapped[c] - ref).T), 90)), float(np.median(np.hypot(*(mapped[c] - ref).T)))) for c in conds}
    centres = np.stack([mapped[c] / he_um for c in conds], axis=1)
    n_native = {k: int(round(v / he_um)) for k, v in SCALES.items()}
    first = centres[:, 0, :]
    key = (np.clip(first[:, 1], 0, None) // 1024).astype(int) * 100000 + (np.clip(first[:, 0], 0, None) // 1024).astype(int)
    order = np.lexsort((first[:, 0], key))
    emb_file = f"{work}/emb.npy"
    flag_file = f"{work}/flags.npy"
    if os.path.exists(emb_file) and os.path.exists(flag_file):
        emb, flags = np.load(emb_file), np.load(flag_file)
        log("embeddings reloaded from", emb_file)
    else:
        t0 = time.time()
        emb, flags = embed(nat["he_native"], centres, n_native, order, "cuda", a.workers)
        log(f"embedded {len(idx)} cells x {len(conds)} conditions x 2 scales in {time.time() - t0:.0f} s")
        np.save(emb_file, emb)
        np.save(flag_file, flags)
    assert np.isfinite(emb.astype(np.float32)).all()
    bx, by, outer, inner = block_folds(sid, layer[:, 0], layer[:, 1])
    run_rows, gene_rows = [], []
    for ci, c in enumerate(conds):
        for si, s in enumerate(SCALE_NAMES):
            t0 = time.time()
            r, const, chosen, n_pred = ridge_blocks(emb[:, ci, si], Y, outer, inner)
            fl = flags[:, ci, si]
            run_rows.append([sid, c, s, float(np.mean(r)), len(r), const, n_pred, len(idx), int(fl.sum()), float(fl.mean()), json.dumps(chosen), disp[c][0], disp[c][1], he_um, n_native[s]])
            for g, v in zip(genes, r):
                gene_rows.append([sid, c, s, g, float(v)])
            log(f"{sid} {c} {s}: mean r {np.mean(r):.4f}, padded {fl.mean():.4f}, alphas {chosen}, {time.time() - t0:.0f} s")
    write_tsv(f"{out}/runs.tsv", ["section", "condition", "scale", "mean_r", "n_genes", "constant_prediction_genes", "n_predicted_cells", "n_cells", "n_padded", "padded_share", "alpha_per_fold", "displacement_from_vendor_p90_um", "displacement_from_vendor_median_um", "he_um_per_px", "native_field_px"], run_rows)
    write_tsv(f"{out}/per_gene.tsv", ["section", "condition", "scale", "gene", "r"], gene_rows)
    write_tsv(f"{out}/targets.tsv", ["section", "gene", "variance_log1p_cp10k"], [[sid, g, float(v)] for g, v in zip(genes, gvar)])
    write_tsv(f"{out}/cells.tsv.gz", ["section", "cell_id", "x_um", "y_um", "block_x", "block_y", "outer_fold"], [[sid, cid[i], float(layer[i, 0]), float(layer[i, 1]), int(bx[i]), int(by[i]), int(outer[i])] for i in range(len(idx))], gz=True)
    write_tsv(f"{out}/crop_flags.tsv.gz", ["section", "cell_id"] + [f"{c}:{s}" for c in conds for s in SCALE_NAMES], [[sid, cid[i]] + [int(flags[i, ci, si]) for ci in range(len(conds)) for si in range(2)] for i in range(len(idx))], gz=True)
    meta = {"section": sid, "status": "ok", "conditions": conds, "skipped_conditions": why, "encoder": "h_optimus_0", "revision": REVISION, "weights": f"{WEIGHTS}/model.safetensors", "weights_sha256": file_sha256(f"{WEIGHTS}/model.safetensors"),
            "cells_in_table": int(len(cells)), "cells_with_counts_pool": int(pool), "cells_sampled": int(len(idx)), "table_cells_without_matrix_column": missing, "he_native": nat["he_native"], "he_um_per_px": he_um, "native_field_px": n_native,
            "seed": int(h64("v10", sid) % 2 ** 32), "wall_s": round(time.time() - t_start, 1), "genes": list(genes)}
    json.dump(meta, open(f"{out}/status.json", "w"))
    if not a.keep_embeddings:
        shutil.rmtree(work, ignore_errors=True)
    log(sid, "done", f"{time.time() - t_start:.0f} s")


if __name__ == "__main__":
    main()
