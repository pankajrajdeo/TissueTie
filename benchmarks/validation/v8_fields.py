import argparse
import csv
import glob
import hashlib
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import v8_geom as G

WORK = "<work>/comparators/work"
CODE = "<work>/comparators/code/common"
WHEEL = "c936bc65f"
WINDOW_UM = 160.0
QUOTA = 6
N_PRACTICE = 6
STRATA = ("fit", "select", "report", "unmeasured")
SECTIONS = ["liver_normal", "kidney_normal", "kidney_prcc", "pancreas_cancer_mm", "lung_cancer_mm", "colon_normal", "colon_cancer",
            "lung_nsclc_io", "ovary_io", "lung_5k", "mouse_brain_5k", "mouse_femur_edta"]
PRACTICE_SECTION = "cervix_5k"
FIELD_COLUMNS = ["field_id", "section", "cohort", "stratum", "window_id", "window_x", "window_y", "target_nucleus_id", "nucleus_row", "layer_x_um", "layer_y_um"]
PRIVATE_COLUMNS = ["field_id", "nucleus_row", "offset_x_um", "offset_y_um", "ring_radius_um"]
COUNT_COLUMNS = ["section", "stratum", "quota", "candidate_windows", "drawn", "shortfall"]


def stratum_of(entry):
    return "unmeasured" if entry["state"] != "measured" else entry["set"]


def field_id(section, stratum, k, practice=False):
    h = hashlib.sha256(f"{section}|{stratum}|{k}|{G.EXPERIMENT}|id".encode()).hexdigest()[:8]
    return ("p" if practice else "f") + h


def window_keys(placed_um):
    return np.floor(np.asarray(placed_um, float) / WINDOW_UM).astype(int)


def eligible_mask(layer_um, vendor, he_hw, he_um, dapi_hw, dapi_um):
    c = np.asarray(layer_um, float)
    dm = G.DAPI_UM / 2.0 + 2.0
    wd, hd = dapi_hw[1] * dapi_um, dapi_hw[0] * dapi_um
    ok = (c[:, 0] >= dm) & (c[:, 0] <= wd - dm) & (c[:, 1] >= dm) & (c[:, 1] <= hd - dm)
    reach = (G.HE_UM / 2.0 + G.OFFSET_UM) * np.sqrt(2.0) + 2.0
    q = G.apply(vendor, c)
    mp = reach / he_um
    ok &= (q[:, 0] >= mp) & (q[:, 0] <= he_hw[1] - mp) & (q[:, 1] >= mp) & (q[:, 1] <= he_hw[0] - mp)
    return ok


def _by_window(keys, ok):
    out = {}
    for i in np.flatnonzero(ok):
        out.setdefault((int(keys[i, 0]), int(keys[i, 1])), []).append(int(i))
    return out


def sample_section(section, window_map, keys, ok, quota=QUOTA):
    rng = np.random.default_rng(G.seed_of(section))
    where = _by_window(keys, ok)
    strata = {s: [] for s in STRATA}
    for e in window_map:
        w = (int(e["x"]), int(e["y"]))
        if w in where:
            strata[stratum_of(e)].append(w)
    picks, counts = [], []
    for s in STRATA:
        cand = sorted(set(strata[s]))
        k = min(quota, len(cand))
        chosen = rng.choice(len(cand), size=k, replace=False) if k else []
        for j in chosen:
            w = cand[int(j)]
            idx = where[w]
            picks.append({"stratum": s, "window": w, "row": idx[int(rng.integers(len(idx)))]})
        counts.append({"section": section, "stratum": s, "quota": quota, "candidate_windows": len(cand), "drawn": int(k), "shortfall": quota - int(k)})
    offsets = rng.uniform(-G.OFFSET_UM, G.OFFSET_UM, size=(len(picks), 2))
    for p, o in zip(picks, offsets):
        p["offset"] = o
    return picks, counts


def sample_practice(section, keys, ok, n=N_PRACTICE):
    rng = np.random.default_rng(G.seed_of(section))
    where = _by_window(keys, ok)
    cand = sorted(where)
    k = min(n, len(cand))
    chosen = rng.choice(len(cand), size=k, replace=False) if k else []
    picks = []
    for j in chosen:
        w = cand[int(j)]
        idx = where[w]
        picks.append({"stratum": "practice", "window": w, "row": idx[int(rng.integers(len(idx)))]})
    offsets = rng.uniform(-G.OFFSET_UM, G.OFFSET_UM, size=(len(picks), 2))
    for p, o in zip(picks, offsets):
        p["offset"] = o
    return picks


def field_rows(section, cohort, picks, ids, centroids, areas):
    public, private = [], []
    seen = {}
    for p in picks:
        k = seen.get(p["stratum"], 0)
        seen[p["stratum"]] = k + 1
        fid = field_id(section, p["stratum"], k, cohort == "practice")
        r = p["row"]
        x, y = p["window"]
        public.append({"field_id": fid, "section": section, "cohort": cohort, "stratum": p["stratum"], "window_id": f"w{x}_{y}", "window_x": x, "window_y": y,
                       "target_nucleus_id": ids[r], "nucleus_row": r, "layer_x_um": round(float(centroids[r, 0]), 3), "layer_y_um": round(float(centroids[r, 1]), 3)})
        private.append({"field_id": fid, "nucleus_row": r, "offset_x_um": round(float(p["offset"][0]), 3), "offset_y_um": round(float(p["offset"][1]), 3),
                        "ring_radius_um": round(G.ring_radius_um(float(areas[r])), 3)})
    return public, private


def polygon_areas(group, x, y):
    order = np.argsort(group, kind="stable")
    g, x, y = group[order], x[order], y[order]
    starts = np.r_[0, np.flatnonzero(np.diff(g)) + 1]
    ends = np.r_[starts[1:], len(g)]
    nxt = np.arange(len(g)) + 1
    nxt[ends - 1] = starts
    return np.abs(np.add.reduceat(x * y[nxt] - x[nxt] * y, starts) / 2.0)


def read_nuclei(xdir, S):
    import pandas as pd
    import pyarrow.parquet as pq
    names = pq.ParquetFile(f"{xdir}/nucleus_boundaries.parquet").schema.names
    keys = [c for c in ("cell_id", "label_id") if c in names]
    df = pd.read_parquet(f"{xdir}/nucleus_boundaries.parquet", columns=keys + ["vertex_x", "vertex_y"])
    group = df.groupby(keys, sort=False, observed=True).ngroup().to_numpy()
    first = df.drop_duplicates(keys)[keys[0]].astype(str).to_numpy()
    x, y = df["vertex_x"].to_numpy(float), df["vertex_y"].to_numpy(float)
    return first, S.polygon_centroids(group, x, y), polygon_areas(group, x, y)


def run_dir(section):
    runs = "v6x" if section in SECTIONS else "*"
    hits = sorted(glob.glob(f"{WORK}/runs/{runs}/tissuetie/{WHEEL}/A/none/{section}"))
    return hits[0]


def image_shape(path):
    import tifffile
    with tifffile.TiffFile(path) as t:
        lv = t.series[0].levels[0]
        return lv.shape[lv.axes.index("Y")], lv.shape[lv.axes.index("X")]


def load_section(section):
    sys.path.insert(0, CODE)
    import indep_score as S
    rdir = run_dir(section)
    inp = json.load(open(f"{rdir}/inputs_run.json"))
    nat = inp["native"]
    he_um, xen_um = float(nat["he_native_um_per_px"]), float(nat["dapi_native_um_per_px"])
    csv_path = glob.glob(f"{nat['xenium_dir']}/*_he_imagealignment.csv")[0]
    Gm = np.loadtxt(csv_path, delimiter=",")
    vendor = G.vendor_layer_um_to_native_px(Gm, xen_um)
    M_A, wmap = None, []
    if section != PRACTICE_SECTION:
        tj = glob.glob(f"{rdir}/project/sections/*/layer/transform.json")[0]
        doc = json.load(open(tj))
        assert not doc.get("warp") and not doc["history"][-1].get("warp"), tj
        M_A = np.asarray(doc["matrix"], float)
        mj = glob.glob(f"{rdir}/project/sections/*/layer/measurement.json")[0]
        wmap = json.load(open(mj))["nucleus"]["window_map"]
    ids, centroids, areas = read_nuclei(nat["xenium_dir"], S)
    return {"section": section, "rdir": rdir, "inp": inp, "he_um": he_um, "xen_um": xen_um, "vendor": vendor, "M_A": M_A, "window_map": wmap,
            "ids": ids, "centroids": centroids, "areas": areas, "he_hw": image_shape(nat["he_native"]), "dapi_hw": image_shape(nat["dapi_native"]),
            "he_native": nat["he_native"], "dapi_native": nat["dapi_native"]}


def draw_section(sec, practice=False):
    ok = eligible_mask(sec["centroids"], sec["vendor"], sec["he_hw"], sec["he_um"], sec["dapi_hw"], sec["xen_um"])
    if practice:
        placed = G.apply(sec["vendor"], sec["centroids"]) * sec["he_um"]
        picks = sample_practice(sec["section"], window_keys(placed), ok)
        counts = [{"section": sec["section"], "stratum": "practice", "quota": N_PRACTICE, "candidate_windows": int(len(set(map(tuple, window_keys(placed)[ok])))),
                   "drawn": len(picks), "shortfall": N_PRACTICE - len(picks)}]
        rows = field_rows(sec["section"], "practice", picks, sec["ids"], sec["centroids"], sec["areas"])
        return rows, counts, int(ok.sum())
    placed = G.apply(sec["M_A"], sec["centroids"])
    picks, counts = sample_section(sec["section"], sec["window_map"], window_keys(placed), ok)
    rows = field_rows(sec["section"], "Untouched", picks, sec["ids"], sec["centroids"], sec["areas"])
    return rows, counts, int(ok.sum())


def write_tsv(path, columns, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--sections", nargs="*", default=SECTIONS)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    public, private, counts = [], [], []
    for section, practice in [(s, False) for s in a.sections] + [(PRACTICE_SECTION, True)]:
        sec = load_section(section)
        (pub, priv), cnt, n_ok = draw_section(sec, practice)
        public += pub
        private += priv
        counts += cnt
        print(section, "nuclei", len(sec["ids"]), "eligible", n_ok, "fields", len(pub), flush=True)
    ids = [r["field_id"] for r in public]
    assert len(set(ids)) == len(ids)
    write_tsv(f"{a.out}/V8_fields.tsv", FIELD_COLUMNS, public)
    write_tsv(f"{a.out}/V8_fields_private.tsv", PRIVATE_COLUMNS, private)
    write_tsv(f"{a.out}/V8_field_counts.tsv", COUNT_COLUMNS, counts)


if __name__ == "__main__":
    main()
