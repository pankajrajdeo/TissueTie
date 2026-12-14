import argparse
import hashlib
import heapq
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

TT = "<work>"
CMP = TT + "/comparators"
V1 = TT + "/validation/V1"
WHEEL = "c936bc65f"
LIMITS = {"nucleus": [1, 1.5, 2, 2.5, 4, 5, 7.5, 10], "tissue": [10, 20, 40, 60]}
TRANSLATIONS = [0, 0.5, 1, 2, 3, 4, 5, 7.5, 10, 15, 20, 28, 30, 40, 60, 100]
GLOBAL_LEVELS = [2, 5, 30]
BLOCK_LEVELS = [10, 40]
CROP_LEVELS = [70, 50]
SPARSE_KEEP = [50, 20, 5]
SPARSE_SHIFT = [0, 5]
BLOCK_SHARE = 0.2
SEED_UM = 160.0


def h64(*parts):
    return int.from_bytes(hashlib.sha256("|".join(map(str, parts)).encode()).digest()[:8], "big")


def fmt(v):
    return f"{v:g}"


def variants(section):
    out = []
    for d in TRANSLATIONS:
        out.append(("translation", fmt(d)))
    for name in ("rotation", "scale"):
        for d in GLOBAL_LEVELS:
            out.append((name, fmt(d)))
    for d in BLOCK_LEVELS:
        out.append(("local_block", fmt(d)))
    for p in CROP_LEVELS:
        out.append(("crop", fmt(p)))
    for k in SPARSE_KEEP:
        for d in SPARSE_SHIFT:
            out.append(("sparse", f"keep{k}_shift{d}"))
    out.append(("unrelated", "mirror"))
    out.append(("unrelated", "next_section"))
    return out


def run_dir(section, set_name):
    return f"{CMP}/work/runs/{set_name}/tissuetie/{WHEEL}/A/none/{section}"


def inputs_of(section, set_name):
    folder = "set1" if set_name == "set1" else "xen"
    return json.load(open(f"{CMP}/work/{folder}/{section}/inputs.json"))


class Section:
    def __init__(self, section, set_name):
        self.id, self.set = section, set_name
        inp = inputs_of(section, set_name)
        self.xdir = inp["native"]["xenium_dir"]
        self.he = inp["native"]["he_native"]
        self.um = float(inp["native"]["he_native_um_per_px"])
        self.transform = run_dir(section, set_name) + f"/project/sections/{section}/layer/transform.json"
        self.doc = json.load(open(self.transform))
        self.matrix = np.vstack([np.asarray(self.doc["matrix"], float).reshape(-1, 3)[:2], [0, 0, 1]])
        self.angle = 2 * math.pi * h64(section) / 2 ** 64


def affine(C, xy):
    return xy @ C[:2, :2].T + C[:2, 2]


def shift_matrix(t):
    C = np.eye(3)
    C[:2, 2] = t
    return C


def about(C, c):
    return shift_matrix(c) @ C @ shift_matrix(-np.asarray(c))


def p90_of(c, cent):
    return float(np.percentile(np.hypot(*(affine(c, cent) - cent).T), 90))


class Context:
    def __init__(self, sec, work):
        from tissuetie.align import tissue_windows
        from tissuetie.propose import entry
        from tissuetie.propose.nucleus_density import WINDOW_UM
        from tissuetie.pyramid import open_pyramid
        from tissuetie.tissue import POROUS, find_tissue

        self.sec, self.work = sec, Path(work)
        self.pyr = open_pyramid(Path(sec.he))
        self.pyr.close = lambda: None
        tissue = find_tissue(self.pyr, POROUS)
        wins = np.asarray(tissue_windows(tissue), float)
        self.cent = wins + WINDOW_UM / 2
        self.idx = np.round(wins / WINDOW_UM).astype(int)
        self.c0 = self.cent.mean(0)
        self.r90 = float(np.percentile(np.hypot(*(self.cent - self.c0).T), 90))
        self.window_um = WINDOW_UM
        self.captured = {}
        original = entry.align
        pyr = self.pyr

        def captured_align(*a, **k):
            out = original(*a, **k)
            self.captured["outcome"] = out
            return out

        entry.align = captured_align
        entry.open_pyramid = lambda path: pyr
        self.cells = None
        self.nuclei = None

    def layer(self):
        if self.cells is None:
            self.cells = pd.read_parquet(self.sec.xdir + "/cells.parquet")
            cols = [c for c in ("cell_id", "label_id", "vertex_x", "vertex_y") if c in self.nuclei_columns()]
            self.nuclei = pd.read_parquet(self.sec.xdir + "/nucleus_boundaries.parquet", columns=cols)
        return self.cells, self.nuclei

    def nuclei_columns(self):
        import pyarrow.parquet as pq
        return pq.ParquetFile(self.sec.xdir + "/nucleus_boundaries.parquet").schema_arrow.names


def write_record(doc, matrix, path):
    d = dict(doc)
    d["matrix"] = np.asarray(matrix, float)[:2].tolist()
    json.dump(d, open(path, "w"))
    return str(path)


def base_bundle(sec, root):
    b = Path(root) / "bundle_base"
    b.mkdir(parents=True, exist_ok=True)
    for f in ("cells.parquet", "nucleus_boundaries.parquet", "experiment.xenium"):
        link = b / f
        if not link.exists():
            os.symlink(f"{sec.xdir}/{f}", link)
    return b


def write_bundle(sec, root, name, cells, nuclei):
    b = Path(root) / f"bundle_{name}"
    shutil.rmtree(b, ignore_errors=True)
    b.mkdir(parents=True)
    cells.to_parquet(b / "cells.parquet", index=False)
    nuclei.to_parquet(b / "nucleus_boundaries.parquet", index=False)
    os.symlink(f"{sec.xdir}/experiment.xenium", b / "experiment.xenium")
    return b


def filter_ids(ctx, keep_mask):
    cells, nuclei = ctx.layer()
    kept = cells[keep_mask]
    return kept.reset_index(drop=True), nuclei[nuclei["cell_id"].isin(set(kept["cell_id"]))].reset_index(drop=True)


def region_keys(ctx):
    n_target = int(math.ceil(BLOCK_SHARE * len(ctx.idx)))
    keys = {tuple(k): i for i, k in enumerate(ctx.idx)}
    start = h64(ctx.sec.id, "block") % len(ctx.idx)
    for attempt in range(len(ctx.idx)):
        seed = (start + attempt) % len(ctx.idx)
        c = ctx.cent[seed]
        taken, heap, seen = [], [(0.0, seed)], {seed}
        while heap and len(taken) < n_target:
            _, i = heapq.heappop(heap)
            taken.append(i)
            ki = tuple(ctx.idx[i])
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    j = keys.get((ki[0] + dx, ki[1] + dy))
                    if j is not None and j not in seen:
                        seen.add(j)
                        heapq.heappush(heap, (float(np.hypot(*(ctx.cent[j] - c))), j))
        if len(taken) >= n_target:
            return taken
    raise RuntimeError("no connected region of the required size")


def placed_xy(ctx, cells):
    return affine(ctx.sec.matrix, cells[["x_centroid", "y_centroid"]].to_numpy(float))


def build(ctx, kind, level, root):
    sec = ctx.sec
    base = base_bundle(sec, root)
    rec = Path(root) / f"record_{kind}_{level}.json"
    th = sec.angle
    info = {"bundle": base, "cleanup": None, "added_p90": None, "outside_by_design": None, "nuclei_changed": False}
    if kind == "translation":
        d = float(level)
        C = shift_matrix([d * math.cos(th), d * math.sin(th)])
        write_record(sec.doc, C @ sec.matrix, rec)
        info["added_p90"] = p90_of(C, ctx.cent)
    elif kind == "rotation":
        d = float(level)
        ang = 2 * math.asin(min(1.0, d / (2 * ctx.r90)))
        c, s = math.cos(ang), math.sin(ang)
        C = about(np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]]), ctx.c0)
        write_record(sec.doc, C @ sec.matrix, rec)
        info["added_p90"] = p90_of(C, ctx.cent)
    elif kind == "scale":
        d = float(level)
        C = about(np.diag([1 + d / ctx.r90, 1 + d / ctx.r90, 1.0]), ctx.c0)
        write_record(sec.doc, C @ sec.matrix, rec)
        info["added_p90"] = p90_of(C, ctx.cent)
    elif kind == "local_block":
        d = float(level)
        cells, nuclei = ctx.layer()
        taken = region_keys(ctx)
        region = {tuple(ctx.idx[i]) for i in taken}
        placed = placed_xy(ctx, cells)
        cell_keys = np.floor(placed / ctx.window_um).astype(int)
        inside = np.fromiter(((int(a), int(b)) in region for a, b in cell_keys), bool, len(cell_keys))
        v = np.array([d * math.cos(th), d * math.sin(th)])
        c2, n2 = cells.copy(), nuclei.copy()
        c2.loc[inside, "x_centroid"] += v[0]
        c2.loc[inside, "y_centroid"] += v[1]
        moved = n2["cell_id"].isin(set(cells["cell_id"][inside])).to_numpy()
        n2.loc[moved, "vertex_x"] += v[0]
        n2.loc[moved, "vertex_y"] += v[1]
        write_record(sec.doc, sec.matrix, rec)
        added = np.zeros(len(ctx.idx))
        added[taken] = float(np.hypot(*(sec.matrix[:2, :2] @ v)))
        info["added_p90"] = float(np.percentile(added, 90))
        info["share_windows_displaced"] = len(taken) / len(ctx.idx)
        info["share_cells_displaced"] = float(inside.mean())
        b = write_bundle(sec, root, f"{kind}_{level}", c2, n2)
        info.update(bundle=b, cleanup=b, nuclei_changed=True)
    elif kind == "crop":
        p = float(level) / 100
        cells, nuclei = ctx.layer()
        x, y = cells["x_centroid"].to_numpy(float), cells["y_centroid"].to_numpy(float)
        keep = (x < x.min() + p * (x.max() - x.min())) & (y < y.min() + p * (y.max() - y.min()))
        c2, n2 = filter_ids(ctx, keep)
        write_record(sec.doc, sec.matrix, rec)
        info["added_p90"] = 0.0
        info["share_cells_kept"] = float(keep.mean())
        b = write_bundle(sec, root, f"{kind}_{level}", c2, n2)
        info.update(bundle=b, cleanup=b, nuclei_changed=True)
    elif kind == "sparse":
        keep_pct, shift = (int(s[len(w):]) for s, w in zip(level.split("_"), ("keep", "shift")))
        cells, nuclei = ctx.layer()
        rng = np.random.default_rng(h64(sec.id, "sparse", keep_pct) % 2 ** 32)
        n = len(cells)
        pick = np.zeros(n, bool)
        pick[rng.choice(n, int(round(keep_pct / 100 * n)), replace=False)] = True
        c2, n2 = filter_ids(ctx, pick)
        C = shift_matrix([shift * math.cos(th), shift * math.sin(th)])
        write_record(sec.doc, C @ sec.matrix, rec)
        info["added_p90"] = p90_of(C, ctx.cent)
        b = write_bundle(sec, root, f"{kind}_{level}", c2, n2)
        info.update(bundle=b, cleanup=b, nuclei_changed=True)
    elif kind == "unrelated" and level == "mirror":
        cells, nuclei = ctx.layer()
        cx = float(cells["x_centroid"].mean())
        c2, n2 = cells.copy(), nuclei.copy()
        c2["x_centroid"] = 2 * cx - c2["x_centroid"]
        n2["vertex_x"] = 2 * cx - n2["vertex_x"]
        write_record(sec.doc, sec.matrix, rec)
        inv = np.linalg.inv(sec.matrix)
        R = np.array([[-1, 0, 2 * cx], [0, 1, 0], [0, 0, 1.0]])
        info["added_p90"] = p90_of(sec.matrix @ R @ inv, ctx.cent)
        b = write_bundle(sec, root, f"{kind}_{level}", c2, n2)
        info.update(bundle=b, cleanup=b, nuclei_changed=True)
    elif kind == "unrelated" and level == "next_section":
        other = NEXT[sec.id]
        o = Section(other, SECTION_SET[other])
        cells, _ = ctx.layer()
        oc = pd.read_parquet(o.xdir + "/cells.parquet")
        import pyarrow.parquet as pq
        names = pq.ParquetFile(o.xdir + "/nucleus_boundaries.parquet").schema_arrow.names
        on = pd.read_parquet(o.xdir + "/nucleus_boundaries.parquet", columns=[c for c in ("cell_id", "label_id", "vertex_x", "vertex_y") if c in names])
        d = np.array([cells["x_centroid"].mean() - oc["x_centroid"].mean(), cells["y_centroid"].mean() - oc["y_centroid"].mean()])
        oc["x_centroid"] += d[0]
        oc["y_centroid"] += d[1]
        on["vertex_x"] += d[0]
        on["vertex_y"] += d[1]
        write_record(sec.doc, sec.matrix, rec)
        info["outside_by_design"] = True
        info["other_section"] = other
        b = write_bundle(sec, root, f"{kind}_{level}", oc, on)
        info.update(bundle=b, cleanup=b, nuclei_changed=True)
    else:
        raise ValueError((kind, level))
    info["record"] = str(rec)
    return info


ONLY = set()
SECTION_SET = {}
NEXT = {}


def parse_cli(text):
    first = (text.strip().splitlines() or [""])[0]
    tier, stat = None, None
    if ": " in first:
        rest = first.split(": ", 1)[1]
        tier = rest.split(",", 1)[0].strip()
        if " um on tissue" in rest:
            try:
                stat = float(rest.split(",", 1)[1].strip().split(" ", 1)[0])
            except ValueError:
                stat = None
    return tier, stat, [ln.strip() for ln in text.strip().splitlines()[1:]]


def run_cli(sec, info, limits, threads="8", timeout=7200):
    exe = os.path.join(os.path.dirname(sys.executable), "tissuetie")
    cmd = [exe, "--threads", threads, "check", info["record"], "--molecular", str(info["bundle"]), "--image", sec.he,
           "--um-per-px", repr(sec.um), "--section", sec.id]
    for k, v in limits:
        cmd += ["--set", f"limits.{k}_um={v}"]
    t0 = time.perf_counter()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        code, out, err = r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        code, out, err = 124, "", f"timed out after {timeout} s"
    wall = time.perf_counter() - t0
    tier, stat, notes = parse_cli(out)
    return {"exit": code, "tier": tier, "statistic": stat, "notes": notes, "stderr": err.strip().splitlines()[-1][:300] if err.strip() else "", "wall_s": round(wall, 1)}


def inproc(ctx, info, limits):
    from tissuetie import cli, workflow
    sets = [f"limits.{k}_um={v}" for k, v in limits]
    ctx.captured.clear()
    r = workflow.check_pair(info["record"], molecular=str(info["bundle"]), image=ctx.sec.he, settings=cli._settings(sets),
                            um_per_px=ctx.sec.um, section=ctx.sec.id, seed=0, log=lambda m: None)
    res = (ctx.captured.get("outcome") or {}).get("result") or {}
    m = res.get("measurement") or {}
    passed = m.get("passed_share") or {}
    return {"tier": r["tier"], "residual_um": r["residual_um"], "covered_share": m.get("covered_share"),
            "passed_nucleus": passed.get("nucleus_level"), "passed_tissue": passed.get("tissue_level"),
            "n_windows": m.get("n_windows"), "n_measured": m.get("n_measured"), "largest_unread_share": m.get("largest_unread_share"),
            "marginal": res.get("marginal"), "reason": m.get("reason"), "notes": r["notes"], "route": m.get("route")}


class Consensus:
    def __init__(self, sec):
        sys.path.insert(0, CMP + "/code/common")
        import indep_score as I
        self.I = I
        d = f"{CMP}/work/indep_final"
        self.wins = json.load(open(f"{d}/{sec.id}_windows.json"))["windows"]
        z = np.load(f"{d}/{sec.id}_seg_consensus.npz", allow_pickle=True)
        self.cents = [np.asarray(c, float).reshape(-1, 2) for c in z["cents"]]
        self.corner = [(w["x0"], w["y0"]) for w in self.wins]
        self.base_nuclei = I.nucleus_centroids(sec.xdir)

    def score(self, matrix, nuclei=None):
        nuclei = self.base_nuclei if nuclei is None else nuclei
        placed = affine(matrix, nuclei)
        det = self.I.window_details(placed, self.corner, self.cents)
        reads = np.asarray([r["read"] for r in det], bool)
        lens = np.asarray([float(np.hypot(*r["vector"])) for r in det])[reads]
        return {"windows": int(reads.sum()), "p50": float(np.percentile(lens, 50)) if len(lens) else None,
                "p90": float(np.percentile(lens, 90)) if len(lens) else None}


def variant_matrix(info):
    return np.vstack([np.asarray(json.load(open(info["record"]))["matrix"], float), [0, 0, 1]])


def enable_cache():
    from tissuetie import workflow
    from tissuetie.propose import entry, nucleus_layer

    memo = {}
    read_molecular, read_beside, find_tissue = workflow.read_molecular, nucleus_layer.read_beside, entry.find_tissue

    def cached_molecular(molecular, **kw):
        key = ("molecular", str(molecular), tuple(sorted((k, str(v)) for k, v in kw.items())))
        if key not in memo:
            memo[key] = read_molecular(molecular, **kw)
        return memo[key]

    def cached_beside(sources, n_cells):
        key = ("beside", tuple(map(str, sources or [])), n_cells)
        if key not in memo:
            memo[key] = read_beside(sources, n_cells)
        return memo[key]

    def cached_tissue(pyr, settings):
        key = ("tissue", id(pyr), str(settings))
        if key not in memo:
            memo[key] = find_tissue(pyr, settings)
        return memo[key]

    workflow.read_molecular, nucleus_layer.read_beside, entry.find_tissue = cached_molecular, cached_beside, cached_tissue


def main_part(ctx, out, eligible):
    path = f"{out}/{ctx.sec.id}_main.jsonl"
    done = {(r["corruption"], r["level"]) for r in map(json.loads, open(path))} if os.path.exists(path) else set()
    cons = Consensus(ctx.sec) if eligible else None
    root = str(ctx.work)
    for kind, level in variants(ctx.sec.id):
        if (kind, level) in done or (ONLY and f"{kind}:{level}" not in ONLY):
            continue
        row = {"section": ctx.sec.id, "corruption": kind, "level": level}
        info = {}
        try:
            info = build(ctx, kind, level, root)
            row.update(planted_added_p90_um=info["added_p90"], outside_by_design=info["outside_by_design"],
                       extra={k: v for k, v in info.items() if k in ("share_windows_displaced", "share_cells_displaced", "share_cells_kept", "other_section")})
            row["cli"] = run_cli(ctx.sec, info, [])
            try:
                row["inproc"] = inproc(ctx, info, [])
            except Exception as exc:
                row["inproc"] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
            if cons is not None:
                nuclei = cons.I.nucleus_centroids(str(info["bundle"])) if info["nuclei_changed"] else None
                row["consensus"] = cons.score(variant_matrix(info), nuclei)
            row["status"] = "ok" if row["cli"]["exit"] in (0, 1) else "failed"
        except Exception as exc:
            row["status"] = "failed"
            row["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
        finally:
            if info.get("cleanup"):
                shutil.rmtree(info["cleanup"], ignore_errors=True)
        with open(path, "a") as f:
            f.write(json.dumps(row) + "\n")


def sweep_part(ctx, out):
    path = f"{out}/{ctx.sec.id}_sweep.jsonl"
    done = {(r["corruption"], r["level"], r["limit_kind"], r["limit"]) for r in map(json.loads, open(path))} if os.path.exists(path) else set()
    root = str(ctx.work)
    for kind, level in variants(ctx.sec.id):
        if kind not in ("translation", "rotation", "scale") or (ONLY and f"{kind}:{level}" not in ONLY):
            continue
        info = build(ctx, kind, level, root)
        for lk, values in LIMITS.items():
            for v in values:
                if (kind, level, lk, v) in done:
                    continue
                row = {"section": ctx.sec.id, "corruption": kind, "level": level, "planted_added_p90_um": info["added_p90"], "limit_kind": lk, "limit": v}
                try:
                    row["inproc"] = inproc(ctx, info, [(lk, v)])
                    row["status"] = "ok"
                except Exception as exc:
                    row["status"] = "failed"
                    row["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
                with open(path, "a") as f:
                    f.write(json.dumps(row) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--section", required=True)
    ap.add_argument("--part", choices=("main", "sweep"), required=True)
    ap.add_argument("--sections", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default=None)
    a = ap.parse_args()
    ONLY.update(a.only.split(",") if a.only else [])
    rows = [ln.split() for ln in open(a.sections) if ln.strip()]
    ids = [r[0] for r in rows]
    for i, r in enumerate(rows):
        SECTION_SET[r[0]] = r[1]
        NEXT[r[0]] = ids[(i + 1) % len(ids)]
    eligible = {r[0]: r[2] == "yes" for r in rows}[a.section]
    os.makedirs(a.out, exist_ok=True)
    work = f"{V1}/work/{a.section}_{a.part}"
    os.makedirs(work, exist_ok=True)
    from tissuetie import memory, threads
    memory.tune()
    threads.configure("8")
    sec = Section(a.section, SECTION_SET[a.section])
    ctx = Context(sec, work)
    if a.part == "main":
        main_part(ctx, a.out, eligible)
    else:
        enable_cache()
        sweep_part(ctx, a.out)
    shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
