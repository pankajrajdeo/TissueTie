import glob, gzip, json, os, shutil, sys, tarfile, time
import numpy as np
import pandas as pd
import tifffile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sections as S

WANT = {"cells.csv.gz", "nucleus_boundaries.csv.gz", "nucleus_boundaries.parquet", "morphology_focus.ome.tif", "morphology.ome.tif", "experiment.xenium"}
TARGET_UM = 1.7


def find_tar(ds, s):
    if ds == "GSE250346":
        tars = [t for t in glob.glob(S.GEO + "/GSM*_output-*__%s__*.tar.gz" % s) if not t.endswith("_transcripts.csv.gz")]
        assert len(tars) == 1, tars
        return tars[0]
    return S.ADJACENT[s]["tar"]


def extract(tar, scratch):
    os.makedirs(scratch, exist_ok=True)
    got = {}
    with tarfile.open(tar, "r|gz") as t:
        for m in t:
            b = os.path.basename(m.name)
            if m.isfile() and b in WANT and b not in got and "/outs/" in "/" + m.name:
                dest = os.path.join(scratch, b)
                with t.extractfile(m) as f, open(dest, "wb") as o:
                    shutil.copyfileobj(f, o, 1 << 24)
                got[b] = dest
    return got


def dapi_level(path, pixel_um):
    with tifffile.TiffFile(path) as tf:
        s = tf.series[0]
        levels = list(s.levels)
        base_w = levels[0].shape[levels[0].axes.index("X")]
        pick = 0
        for i, l in enumerate(levels):
            w = l.shape[l.axes.index("X")]
            if pixel_um * base_w / w <= TARGET_UM * 1.5:
                pick = i
        L = levels[pick]
        arr = L.asarray()
        ax = L.axes
        for a in ("Z", "C", "S"):
            while a in ax:
                arr = arr.max(axis=ax.index(a)) if a == "Z" else np.take(arr, 0, axis=ax.index(a))
                ax = ax.replace(a, "", 1)
        w = L.shape[L.axes.index("X")]
        return arr, pixel_um * base_w / w, {"axes": s.axes, "level": pick, "n_levels": len(levels), "base_shape": list(levels[0].shape)}


def run(ds, s):
    out = S.workdir(ds, s)
    os.makedirs(out, exist_ok=True)
    if os.path.exists(out + "/prep.json"):
        print("exists", ds, s)
        return
    t0 = time.time()
    tar = find_tar(ds, s)
    scratch = os.path.join(S.TT, "tmp", "xen_%s_%s" % (ds, s))
    try:
        got = extract(tar, scratch)
        print("extracted", {k: os.path.getsize(v) for k, v in got.items()}, round(time.time() - t0), flush=True)
        px = 0.2125
        if "experiment.xenium" in got:
            px = float(json.load(open(got["experiment.xenium"])).get("pixel_size", 0.2125))
        morph = got.get("morphology_focus.ome.tif") or got["morphology.ome.tif"]
        arr, um, info = dapi_level(morph, px)
        np.save(out + "/dapi.npy", np.clip(arr, 0, 65535).astype(np.uint16))
        nb = pd.read_csv(got["nucleus_boundaries.csv.gz"], usecols=["cell_id", "vertex_x", "vertex_y"])
        nuc = nb.groupby("cell_id")[["vertex_x", "vertex_y"]].mean().values.astype(np.float32)
        np.save(out + "/nuclei_um.npy", nuc)
        cells = pd.read_csv(got["cells.csv.gz"], usecols=["x_centroid", "y_centroid"]).values.astype(np.float32)
        np.save(out + "/cells_um.npy", cells)
        json.dump({"dataset": ds, "section": s, "tar": os.path.basename(tar), "pixel_um": px, "dapi_um_per_px": um, "dapi_shape_hw": list(arr.shape), "dapi": info,
                   "n_nuclei": int(len(nuc)), "n_cells": int(len(cells)), "nuc_extent_um": [float(nuc[:, 0].min()), float(nuc[:, 1].min()), float(nuc[:, 0].max()), float(nuc[:, 1].max())],
                   "morphology_bytes": os.path.getsize(morph), "seconds": time.time() - t0}, open(out + "/prep.json", "w"), indent=1)
        print("done", ds, s, round(time.time() - t0), flush=True)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    ds, s = sys.argv[1], sys.argv[2]
    if ds == "GSE250346":
        assert s in S.GSE250346_TRAIN
    run(ds, s)
