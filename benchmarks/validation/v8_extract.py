import argparse
import csv
import glob
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import v8_affine as A
import v8_fields as F
import v8_geom as G

LO_PCT, HI_PCT = 1.0, 99.8
CENTRE_UM = 2.5
LOCAL_UM = 40.0
CONTROL_TRANSLATIONS = (5.0, 10.0, 30.0)
CONTROL_ROTATION_UM = 30.0
AFFINE_COLUMNS = ["a11", "a12", "tx", "a21", "a22", "ty"]
KEY_COLUMNS = (["field_id", "section", "dapi_w_px", "he_w_px", "px_um", "he_um_per_px"] + [f"dapi_{c}" for c in AFFINE_COLUMNS] + [f"he_{c}" for c in AFFINE_COLUMNS]
               + ["offset_x_um", "offset_y_um", "ring_x_px", "ring_y_px", "ring_r_px", "dapi_lo", "dapi_hi", "centre_ratio"])
PLACEMENT_COLUMNS = ["field_id", "label", "tool", "setting", "start", "mapping", "px_um", "py_um", "j11", "j12", "j21", "j22", "fit_max_um"]
MAPPING_COLUMNS = A.MAPPING_COLUMNS
CONTROL_COLUMNS = ["section", "control", "added_p90_um", "centre_x_um", "centre_y_um", "r90_um", "angle_deg", "n_windows"]


def read_box(arr, axes, r0, r1, c0, c1):
    if axes.startswith("YX"):
        return np.asarray(arr[r0:r1, c0:c1])
    return np.moveaxis(np.asarray(arr[:, r0:r1, c0:c1]), 0, -1)


def resample(arr, axes, A_native, n, shape_hw, channel0=False):
    import cv2
    corners = G.apply(A_native, [[0, 0], [n, 0], [0, n], [n, n]])
    c0 = max(int(math.floor(corners[:, 0].min())) - 3, 0)
    r0 = max(int(math.floor(corners[:, 1].min())) - 3, 0)
    c1 = min(int(math.ceil(corners[:, 0].max())) + 3, shape_hw[1])
    r1 = min(int(math.ceil(corners[:, 1].max())) + 3, shape_hw[0])
    src = read_box(arr, axes, r0, r1, c0, c1)
    if channel0 and src.ndim == 3:
        src = src[..., 0]
    src = np.ascontiguousarray(src).astype(np.float32) if channel0 else np.ascontiguousarray(src[..., :3])
    L = A_native[:, :2]
    t = A_native[:, 2] + L @ np.array([0.5, 0.5]) - 0.5 - np.array([c0, r0])
    M = np.hstack([L, t[:, None]])
    out = cv2.warpAffine(src, M, (n, n), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REFLECT)
    return out


def stretch(raw, lo_pct=LO_PCT, hi_pct=HI_PCT):
    lo, hi = np.percentile(raw, [lo_pct, hi_pct])
    if hi <= lo:
        hi = lo + 1.0
    return np.clip((raw - lo) / (hi - lo), 0.0, 1.0), float(lo), float(hi)


def centre_ratio(raw, px_um=G.PX_UM):
    n = raw.shape[0]
    yy, xx = np.mgrid[:n, :n]
    r = np.hypot(xx + 0.5 - n / 2.0, yy + 0.5 - n / 2.0) * px_um
    return float(raw[r <= CENTRE_UM].mean() / max(float(np.median(raw)), 1e-6))


def local_affine(T, S, c, row, nuclei):
    c = np.asarray(c, float)
    if isinstance(T, S.Stored):
        d = np.hypot(*(nuclei - c).T)
        sel = np.flatnonzero(d <= LOCAL_UM)
        if len(sel) < 8:
            sel = np.argsort(d)[:12]
        X = S.fit_affine(nuclei[sel], T.mapped[sel])
        fit = np.c_[nuclei[sel], np.ones(len(sel))] @ X - T.mapped[sel]
        return T.mapped[row] + T.shift, X[:2].T, float(np.abs(fit).max())
    if isinstance(T, S.Transform):
        return T(c[None])[0], T.X[:2].T, 0.0
    h = 2.0
    out = T(c + np.array([[0, 0], [h, 0], [-h, 0], [0, h], [0, -h]], float))
    J = np.c_[(out[1] - out[2]) / (2 * h), (out[3] - out[4]) / (2 * h)]
    return out[0], J, 0.0


def affine_placement(A, c):
    A = np.asarray(A, float)
    return G.apply(A, np.asarray(c, float)[None])[0], A[:, :2], 0.0


def controls_of(section, M_A, window_map):
    cent = (np.array([[e["x"], e["y"]] for e in window_map], float) + 0.5) * F.WINDOW_UM
    c0 = cent.mean(0)
    r90 = float(np.percentile(np.hypot(*(cent - c0).T), 90))
    th = 2 * math.pi * G.h64(section) / 2 ** 64
    out = {}
    for d in CONTROL_TRANSLATIONS:
        C = np.eye(3)
        C[:2, 2] = [d * math.cos(th), d * math.sin(th)]
        out[f"translate{d:g}"] = (C, {"angle_deg": math.degrees(th)})
    ang = 2 * math.asin(min(1.0, CONTROL_ROTATION_UM / (2 * r90)))
    R = np.array([[math.cos(ang), -math.sin(ang), 0], [math.sin(ang), math.cos(ang), 0], [0, 0, 1.0]])
    S1, S2 = np.eye(3), np.eye(3)
    S1[:2, 2], S2[:2, 2] = c0, -c0
    out[f"rotate{CONTROL_ROTATION_UM:g}"] = (S1 @ R @ S2, {"angle_deg": math.degrees(ang)})
    rows = []
    for name, (C, info) in out.items():
        added = np.percentile(np.hypot(*(G.apply(C[:2], cent) - cent).T), 90)
        rows.append({"section": section, "control": name, "added_p90_um": round(float(added), 3), "centre_x_um": round(float(c0[0]), 3), "centre_y_um": round(float(c0[1]), 3),
                     "r90_um": round(r90, 3), "angle_deg": round(info["angle_deg"], 4), "n_windows": len(cent)})
    return {k: v[0] for k, v in out.items()}, rows


def tool_cells(section, work=F.WORK):
    for res in sorted(glob.glob(f"{work}/runs/v6x/*/*/*/none/{section}/result.json")):
        rdir = os.path.dirname(res)
        parts = rdir.replace(os.sep, "/").split("/")
        yield rdir, parts[-5], parts[-4], parts[-3]


def mappings_for(sec, S, work=F.WORK):
    nuclei = sec["centroids"]
    rows = []
    explorer = G.explorer_layer_um_to_image_um(sec["vendor"], sec["he_um"])

    def row(label, tool, setting, start, stage, status, **kw):
        r = {"section": sec["section"], "label": label, "tool": tool, "setting": setting, "start": start, "scored_stage": stage, "v7_status": status}
        r.update(A.affine_values(kw.pop("matrix", None)))
        r.update(kw)
        return r

    rows.append(row("explorer", "explorer", "", "", "vendor_matrix", A.EXPRESSIBLE, matrix=explorer, v7_matrix_source=A.EXPLORER_SOURCE))
    controls, _ = controls_of(sec["section"], sec["M_A"], sec["window_map"])
    for name in controls:
        rows.append(row(f"tissuetie/{F.WHEEL}/A+{name}", "tissuetie", F.WHEEL, f"A+{name}", "control_on_stored_affine", A.NOT_A_V7_CELL))
    for rdir, tool, setting, start in tool_cells(sec["section"], work):
        T, how, _ = S.tool_transform(rdir, tool, len(nuclei))
        if T is None:
            continue
        label = f"{tool}/{setting}/{start}"
        stage = A.stage_of(how)
        if tool == "tissuetie":
            rows.append(row(label, tool, setting, start, stage, A.NOT_A_V7_CELL))
            continue
        try:
            d = A.cell_affine(rdir, start)
        except Exception as exc:
            d = {"matrix": None, "projective_term": None, "affine_fit_max_um": None, "matrix_source": None, "reason": f"{type(exc).__name__}: {str(exc)[:200]}"}
        r = row(label, tool, setting, start, stage, A.status_of(d), matrix=d["matrix"], v7_reason=d["reason"] or "", v7_matrix_source=d["matrix_source"] or "",
                v7_projective_term="" if d["projective_term"] is None else repr(d["projective_term"]), v7_affine_fit_max_um="" if d["affine_fit_max_um"] is None else repr(d["affine_fit_max_um"]))
        if d["matrix"] is not None and not isinstance(T, S.ToolApplied):
            diff = np.hypot(*(np.asarray(T(nuclei), float) - A.apply(d["matrix"], nuclei)).T)
            r["scored_vs_v7_p90_um"], r["scored_vs_v7_max_um"] = round(float(np.percentile(diff, 90)), 4), round(float(diff.max()), 4)
        rows.append(r)
    return rows


def placements_for(sec, S, fields):
    nuclei = sec["centroids"]
    out = []
    explorer = G.explorer_layer_um_to_image_um(sec["vendor"], sec["he_um"])
    methods = [("explorer", "explorer", "", "", "exact", lambda c, r: affine_placement(explorer, c))]
    M3 = G.to3(sec["M_A"])
    controls, control_rows = controls_of(sec["section"], sec["M_A"], sec["window_map"])
    for name, C in controls.items():
        P = (C @ M3)[:2]
        methods.append((f"tissuetie/{F.WHEEL}/A+{name}", "tissuetie", F.WHEEL, f"A+{name}", "control", lambda c, r, P=P: affine_placement(P, c)))
    skipped = []
    for rdir, tool, setting, start in tool_cells(sec["section"]):
        T, how, mapping = S.tool_transform(rdir, tool, len(nuclei))
        if T is None:
            skipped.append((f"{tool}/{setting}/{start}", how))
            continue
        methods.append((f"{tool}/{setting}/{start}", tool, setting, start, mapping, lambda c, r, T=T: local_affine(T, S, c, r, nuclei)))
    for f in fields:
        c = np.array([float(f["layer_x_um"]), float(f["layer_y_um"])])
        r = int(f["nucleus_row"])
        for label, tool, setting, start, mapping, fn in methods:
            p, J, fit = fn(c, r)
            out.append({"field_id": f["field_id"], "label": label, "tool": tool, "setting": setting, "start": start, "mapping": mapping, "px_um": round(float(p[0]), 4),
                        "py_um": round(float(p[1]), 4), "j11": round(float(J[0, 0]), 8), "j12": round(float(J[0, 1]), 8), "j21": round(float(J[1, 0]), 8),
                        "j22": round(float(J[1, 1]), 8), "fit_max_um": round(fit, 4)})
    return out, control_rows, skipped


def key_row(field, priv, sec, dapi_aff, he_aff, ring_r_px, lo, hi, ratio):
    row = {"field_id": field["field_id"], "section": field["section"], "dapi_w_px": G.n_px(G.DAPI_UM), "he_w_px": G.n_px(G.HE_UM), "px_um": G.PX_UM, "he_um_per_px": sec["he_um"],
           "offset_x_um": priv["offset_x_um"], "offset_y_um": priv["offset_y_um"], "ring_x_px": G.n_px(G.DAPI_UM) / 2.0, "ring_y_px": G.n_px(G.DAPI_UM) / 2.0,
           "ring_r_px": round(ring_r_px, 3), "dapi_lo": round(lo, 3), "dapi_hi": round(hi, 3), "centre_ratio": round(ratio, 4)}
    for k, v in zip(AFFINE_COLUMNS, np.asarray(dapi_aff, float).ravel()):
        row[f"dapi_{k}"] = repr(float(v))
    for k, v in zip(AFFINE_COLUMNS, np.asarray(he_aff, float).ravel()):
        row[f"he_{k}"] = repr(float(v))
    return row


def cut_section(sec, S, fields, privates, out):
    import cv2
    _, he_arr, he_axes = S.open_native(sec["he_native"])
    _, dapi_arr, dapi_axes = S.open_native(sec["dapi_native"])
    keys, public = [], []
    for f in fields:
        priv = privates[f["field_id"]]
        c = np.array([float(f["layer_x_um"]), float(f["layer_y_um"])])
        d_aff = G.dapi_affine(c)
        d_native = G.compose(np.diag([1.0 / sec["xen_um"], 1.0 / sec["xen_um"], 1.0]), d_aff)
        raw = resample(dapi_arr, dapi_axes, d_native, G.n_px(G.DAPI_UM), sec["dapi_hw"], channel0=True)
        scaled, lo, hi = stretch(raw)
        h_aff = G.he_affine(c, [float(priv["offset_x_um"]), float(priv["offset_y_um"])], sec["vendor"])
        he = resample(he_arr, he_axes, h_aff, G.n_px(G.HE_UM), sec["he_hw"])
        he = np.clip(he, 0, 255).astype(np.uint8)
        fid = f["field_id"]
        cv2.imwrite(f"{out}/crops/{fid}_dapi.png", np.round(scaled * 255).astype(np.uint8))
        cv2.imwrite(f"{out}/crops/{fid}_he.png", he[..., ::-1])
        ring_r = float(priv["ring_radius_um"]) / G.PX_UM
        keys.append(key_row(f, priv, sec, d_aff, h_aff, ring_r, lo, hi, centre_ratio(raw)))
        public.append({"id": fid, "practice": f["cohort"] == "practice", "dapi": {"file": f"crops/{fid}_dapi.png", "w": G.n_px(G.DAPI_UM), "h": G.n_px(G.DAPI_UM)},
                       "he": {"file": f"crops/{fid}_he.png", "w": G.n_px(G.HE_UM), "h": G.n_px(G.HE_UM)},
                       "ring": {"x": G.n_px(G.DAPI_UM) / 2.0, "y": G.n_px(G.DAPI_UM) / 2.0, "r": round(ring_r, 3)}, "px_um": G.PX_UM})
    return keys, public


def read_tsv(path):
    return list(csv.DictReader(open(path), delimiter="\t"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fields")
    ap.add_argument("--out", required=True)
    ap.add_argument("--sections", nargs="*")
    ap.add_argument("--mappings_only", action="store_true")
    a = ap.parse_args()
    sys.path.insert(0, F.CODE)
    import indep_score as S
    if a.mappings_only:
        os.makedirs(a.out, exist_ok=True)
        rows = []
        for section in a.sections or F.SECTIONS:
            rows += mappings_for(F.load_section(section), S)
            print(section, "mapping rows", len(rows), flush=True)
        F.write_tsv(f"{a.out}/V8_mappings.tsv", MAPPING_COLUMNS, rows)
        return
    if not a.fields:
        ap.error("--fields is required unless --mappings_only")
    os.makedirs(f"{a.out}/crops", exist_ok=True)
    fields = read_tsv(f"{a.fields}/V8_fields.tsv")
    privates = {r["field_id"]: r for r in read_tsv(f"{a.fields}/V8_fields_private.tsv")}
    order = [s for s in dict.fromkeys(f["section"] for f in fields) if not a.sections or s in a.sections]
    keys, public, placements, controls, notes, mappings = [], [], [], [], [], []
    for section in order:
        sec = F.load_section(section)
        mine = [f for f in fields if f["section"] == section]
        k, p = cut_section(sec, S, mine, privates, a.out)
        keys += k
        public += p
        if section != F.PRACTICE_SECTION:
            pl, cr, skipped = placements_for(sec, S, mine)
            mappings += mappings_for(sec, S)
            placements += pl
            controls += cr
            notes += [(section, label, how) for label, how in skipped]
        ratios = [float(r["centre_ratio"]) for r in k]
        print(section, "fields", len(mine), "centre_ratio_median", round(float(np.median(ratios)), 3), "min", round(min(ratios), 3), flush=True)
    F.write_tsv(f"{a.out}/V8_key.tsv", KEY_COLUMNS, keys)
    F.write_tsv(f"{a.out}/V8_placements.tsv", PLACEMENT_COLUMNS, placements)
    F.write_tsv(f"{a.out}/V8_mappings.tsv", MAPPING_COLUMNS, mappings)
    F.write_tsv(f"{a.out}/V8_controls.tsv", CONTROL_COLUMNS, controls)
    F.write_tsv(f"{a.out}/V8_placements_skipped.tsv", ["section", "label", "reason"], [dict(zip(("section", "label", "reason"), n)) for n in notes])
    json.dump(public, open(f"{a.out}/V8_public_fields.json", "w"))


if __name__ == "__main__":
    main()
