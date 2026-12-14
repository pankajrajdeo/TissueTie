import csv
import hashlib
import importlib
import json
import os
import re
import sys
from pathlib import Path

import numpy as np
import pytest

MODULES = Path(os.environ.get("V8_MODULE_DIR", Path(__file__).resolve().parents[1] / "benchmarks" / "validation"))
sys.path.insert(0, str(MODULES))
G = importlib.import_module("v8_geom")
X = importlib.import_module("v8_extract")
F = importlib.import_module("v8_fields")
K = importlib.import_module("v8_kit")
SC = importlib.import_module("v8_score")
A = importlib.import_module("v8_affine")

HE_UM = 0.2737751366283048
XEN_UM = 0.2125
SECTIONS = ["sec_a", "sec_b", "sec_c"]


def vendor_matrix():
    th = np.radians(90.0)
    R = np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]]) @ np.diag([-1.0, 1.0])
    lin = R / HE_UM
    return np.hstack([lin, np.array([[800.0], [800.0]])])


def test_seed_is_the_sha256_of_the_section_and_v8():
    digest = hashlib.sha256(b"liver_normal|V8").digest()
    assert G.seed_of("liver_normal") == int.from_bytes(digest[:8], "big")
    assert G.seed_of("liver_normal") != G.seed_of("kidney_normal")


def blob_image(shape_hw, bx, by, sigma, channels=None):
    yy, xx = np.mgrid[:shape_hw[0], :shape_hw[1]]
    img = np.exp(-(((xx + 0.5 - bx) ** 2) + ((yy + 0.5 - by) ** 2)) / (2 * sigma ** 2)) * 1000.0
    if channels:
        img = np.repeat(img[..., None], channels, axis=2)
    return img.astype(np.float32)


def centroid(crop):
    crop = crop.astype(float)
    if crop.ndim == 3:
        crop = crop[..., 0]
    w = np.clip(crop - 0.05 * crop.max(), 0, None)
    yy, xx = np.mgrid[:crop.shape[0], :crop.shape[1]]
    return np.array([((xx + 0.5) * w).sum() / w.sum(), ((yy + 0.5) * w).sum() / w.sum()])


def test_he_crop_maps_back_to_native_pixels():
    V = vendor_matrix()
    target = np.array([10.0, 20.0])
    offset = np.array([7.0, -9.0])
    aff = G.he_affine(target, offset, V)
    n = G.n_px(G.HE_UM)
    truth = G.apply(V, target + offset + np.array([3.0, -2.0]))[0]
    img = blob_image((1200, 1200), truth[0], truth[1], 9.0, 3)
    crop = X.resample(img, "YXS", aff, n, (1200, 1200))
    found = centroid(crop)
    assert np.allclose(G.apply(aff, found)[0], truth, atol=0.1)


def test_dapi_crop_maps_back_to_layer_um():
    target = np.array([140.0, 90.0])
    aff = G.dapi_affine(target)
    to_native = G.compose(np.diag([1.0 / XEN_UM, 1.0 / XEN_UM, 1.0]), aff)
    n = G.n_px(G.DAPI_UM)
    truth_um = target + np.array([4.0, -3.5])
    img = blob_image((1400, 1400), truth_um[0] / XEN_UM, truth_um[1] / XEN_UM, 8.0)
    crop = X.resample(img, "YX", to_native, n, (1400, 1400), channel0=True)
    found = centroid(crop)
    assert np.allclose(G.apply(aff, found)[0], truth_um, atol=0.05)


def test_crop_pixel_size_is_a_quarter_micrometre():
    aff = G.dapi_affine([0.0, 0.0])
    assert np.isclose(np.hypot(aff[0, 0], aff[1, 0]), 0.25)
    assert G.n_px(G.DAPI_UM) == 256 and G.n_px(G.HE_UM) == 384
    he = G.he_affine([0, 0], [0, 0], vendor_matrix())
    assert np.isclose(np.sqrt(abs(np.linalg.det(he[:, :2]))), 0.25 / HE_UM)


def window_map(n_fit, n_sel, n_rep, n_un):
    out, x = [], 0
    for name, n, state in (("fit", n_fit, "measured"), ("select", n_sel, "measured"), ("report", n_rep, "measured"), ("fit", n_un, "inconclusive")):
        for _ in range(n):
            out.append({"x": x, "y": 0, "state": state, "set": name})
            x += 1
    return out


def lattice(n_windows, per_window=3):
    keys = np.repeat(np.array([[x, 0] for x in range(n_windows)]), per_window, axis=0)
    return keys, np.ones(len(keys), bool)


def test_sampling_takes_six_per_stratum_at_most_one_per_window_and_records_shortfalls():
    wm = window_map(40, 30, 4, 0)
    keys, ok = lattice(len(wm))
    picks, counts = F.sample_section("sec_a", wm, keys, ok)
    by = {}
    for p in picks:
        by.setdefault(p["stratum"], []).append(p)
    assert len(by["fit"]) == 6 and len(by["select"]) == 6
    assert len(by["report"]) == 4 and "unmeasured" not in by
    windows = [p["window"] for p in picks]
    assert len(set(windows)) == len(windows)
    short = {c["stratum"]: c["shortfall"] for c in counts}
    assert short == {"fit": 0, "select": 0, "report": 2, "unmeasured": 6}
    assert all(np.all(np.abs(p["offset"]) <= G.OFFSET_UM) for p in picks)
    again, _ = F.sample_section("sec_a", wm, keys, ok)
    assert [(p["stratum"], p["window"], p["row"]) for p in again] == [(p["stratum"], p["window"], p["row"]) for p in picks]
    other, _ = F.sample_section("sec_b", wm, keys, ok)
    assert [p["window"] for p in other] != [p["window"] for p in picks]


def test_unmeasured_stratum_is_the_windows_the_run_did_not_measure():
    wm = window_map(10, 10, 10, 8)
    keys, ok = lattice(len(wm))
    picks, _ = F.sample_section("sec_a", wm, keys, ok)
    inconclusive = {(e["x"], e["y"]) for e in wm if e["state"] != "measured"}
    chosen = {p["window"] for p in picks if p["stratum"] == "unmeasured"}
    assert len(chosen) == 6 and chosen <= inconclusive
    assert not ({p["window"] for p in picks if p["stratum"] != "unmeasured"} & inconclusive)


def test_ineligible_nuclei_are_never_drawn():
    wm = window_map(12, 12, 12, 12)
    keys, ok = lattice(len(wm))
    ok[::2] = False
    picks, _ = F.sample_section("sec_a", wm, keys, ok)
    assert all(ok[p["row"]] for p in picks)


def make_dataset(tmp_path, per_section, shift_by_label, reader_noise=(0.0, 0.0), skip=(), n_extra_practice=2, reader_noise_1=(0.0, 0.0), skip_2=(), skip_reason="ambiguous"):
    rng = np.random.default_rng(3)
    V = vendor_matrix()
    explorer = G.explorer_layer_um_to_image_um(V, HE_UM)
    fields, key, placements, r1, r2 = [], [], [], [], []
    labels = {"explorer": ("explorer", "", "", "exact")}
    for lab in shift_by_label:
        tool, setting, start = lab.split("/")
        labels[lab] = (tool, setting, start, "exact")
    ts = "2026-01-01T00:00:00Z"
    k = 0

    def reader_row(reader, fid, practice, dxy=None, hxy=None, skipped=""):
        row = {"reader": reader, "field_id": fid, "practice": int(practice), "dapi_x": "", "dapi_y": "", "he_x": "", "he_y": "", "skip_reason": skipped, "seconds": 5, "timestamp": ts}
        if dxy is not None:
            row.update({"dapi_x": f"{dxy[0]:.2f}", "dapi_y": f"{dxy[1]:.2f}", "he_x": f"{hxy[0]:.2f}", "he_y": f"{hxy[1]:.2f}"})
        return row

    plan = [(s, "Untouched", n) for s, n in per_section.items()] + [("cervix", "practice", n_extra_practice)]
    for section, cohort, n in plan:
        for i in range(n):
            k += 1
            fid = f"{'p' if cohort == 'practice' else 'f'}{k:08x}"
            c = rng.uniform(500, 3000, 2)
            off = rng.uniform(-12, 12, 2)
            dapi_aff, he_aff = G.dapi_affine(c), G.he_affine(c, off, V)
            fields.append({"field_id": fid, "section": section, "cohort": cohort, "stratum": "practice" if cohort == "practice" else F.STRATA[i % 4], "window_id": f"w{i}_0", "window_x": i, "window_y": 0,
                           "target_nucleus_id": f"n{k}", "nucleus_row": k, "layer_x_um": c[0], "layer_y_um": c[1]})
            row = {"field_id": fid, "section": section, "dapi_w_px": 256, "he_w_px": 384, "px_um": 0.25, "he_um_per_px": HE_UM}
            for pre, a in (("dapi", dapi_aff), ("he", he_aff)):
                for name, v in zip(X.AFFINE_COLUMNS, a.ravel()):
                    row[f"{pre}_{name}"] = repr(float(v))
            key.append(row)
            truth_img = G.apply(explorer, c)[0]
            for lab, (tool, setting, start, mapping) in labels.items():
                spec = shift_by_label.get(lab)
                if lab == "explorer" or (isinstance(spec, dict) and section not in spec):
                    shift = np.zeros(2)
                else:
                    shift = np.asarray(spec[section][i] if isinstance(spec, dict) else spec)
                p = truth_img + shift
                placements.append({"field_id": fid, "label": lab, "tool": tool, "setting": setting, "start": start, "mapping": mapping, "px_um": p[0], "py_um": p[1],
                                   "j11": explorer[0, 0], "j12": explorer[0, 1], "j21": explorer[1, 0], "j22": explorer[1, 1], "fit_max_um": 0})
            d_click = np.linalg.solve(dapi_aff[:, :2], c - dapi_aff[:, 2])
            h_native = truth_img / HE_UM
            noise1 = np.asarray(reader_noise_1) / HE_UM
            noise2 = np.asarray(reader_noise) / HE_UM
            h1 = np.linalg.solve(he_aff[:, :2], h_native + noise1 - he_aff[:, 2])
            h2 = np.linalg.solve(he_aff[:, :2], h_native + noise2 - he_aff[:, 2])
            if fid in skip:
                r1.append(reader_row("reader_1", fid, cohort == "practice", skipped=skip_reason))
            else:
                r1.append(reader_row("reader_1", fid, cohort == "practice", d_click, h1))
            if fid in skip_2:
                r2.append(reader_row("reader_2", fid, cohort == "practice", skipped=skip_reason))
            else:
                r2.append(reader_row("reader_2", fid, cohort == "practice", d_click, h2))
    return fields, key, placements, r1, r2


def write(path, columns, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def default_mappings(fields, placements):
    explorer = G.explorer_layer_um_to_image_um(vendor_matrix(), HE_UM)
    sec_of = {f["field_id"]: f["section"] for f in fields}
    rows, seen = [], set()
    for p in placements:
        k = (sec_of[p["field_id"]], p["label"])
        if k in seen:
            continue
        seen.add(k)
        tool = p["tool"]
        row = {"section": k[0], "label": p["label"], "tool": tool, "setting": p["setting"], "start": p["start"]}
        if tool == "explorer":
            row.update(scored_stage="vendor_matrix", v7_status="expressible", v7_matrix_source=A.EXPLORER_SOURCE)
        elif tool == "tissuetie":
            row.update(scored_stage="stored_affine_record", v7_status="not_a_v7_cell")
        else:
            row.update(scored_stage="final_mapping_sampled", v7_status="expressible", v7_matrix_source="matrix_um")
        if row["v7_status"] == "expressible":
            for name, v in zip(A.AFFINE_COLUMNS, explorer.ravel()):
                row[name] = repr(float(v))
        rows.append(row)
    return rows


def default_v7(mappings):
    rows = []
    for m in mappings:
        if m["tool"] == "tissuetie":
            continue
        explorer = m["tool"] == "explorer"
        rows.append({"cohort_group": "Untouched", "section": m["section"], "tool_id": m["tool"], "setting": m["setting"], "start": "-" if explorer else m["start"],
                     "row_type": "vendor" if explorer else "counted", "status": "ok", "reason": "", "displacement_um": "0.5", "displacement_basis": "stored 90th percentile of the final mapping",
                     "displacement_class": "within_3um", "tier": "nucleus_verified", "matrix_source": m["v7_matrix_source"]})
    return rows


V7_COLUMNS = ["cohort_group", "section", "tool_id", "setting", "start", "row_type", "status", "reason", "displacement_um", "displacement_basis", "displacement_class", "tier", "matrix_source"]


def stage(tmp_path, fields, key, placements, r1, r2, readme_hashes=True, mappings=None, v7=None):
    d = tmp_path
    write(d / "fields.tsv", F.FIELD_COLUMNS, fields)
    write(d / "key.tsv", list(key[0].keys()), key)
    write(d / "placements.tsv", X.PLACEMENT_COLUMNS, placements)
    write(d / "r1.tsv", SC.READER_COLUMNS, r1)
    write(d / "r2.tsv", SC.READER_COLUMNS, r2)
    mappings = default_mappings(fields, placements) if mappings is None else mappings
    write(d / "mappings.tsv", A.MAPPING_COLUMNS, mappings)
    write(d / "v7.tsv", V7_COLUMNS, default_v7(mappings) if v7 is None else v7)
    lines = ["# README", ""]
    if readme_hashes:
        lines += [f"| V8_reader_1.tsv | {SC.sha256_file(d / 'r1.tsv')} |", f"| V8_reader_2.tsv | {SC.sha256_file(d / 'r2.tsv')} |"]
    (d / "README.md").write_text("\n".join(lines))
    return {"readme": str(d / "README.md"), "fields": str(d / "fields.tsv"), "readers": {"reader_1": str(d / "r1.tsv"), "reader_2": str(d / "r2.tsv")}, "key": str(d / "key.tsv"),
            "placements": str(d / "placements.tsv"), "mappings": str(d / "mappings.tsv"), "v7": str(d / "v7.tsv"), "tiers": str(d / "none.tsv"), "runs": str(d / "none2.tsv"),
            "out": str(d / "out")}


def rows_of(path):
    return list(csv.DictReader(open(path), delimiter="\t"))


def section_row(res, section, label):
    return next(r for r in res["sections"] if r["section"] == section and r["label"] == label)


def unit_shift(norm, angle=0.7):
    return np.array([norm * np.cos(angle), norm * np.sin(angle)])


def test_planted_five_micrometre_offset_scores_five_micrometres(tmp_path):
    lab = "tissuetie/c936bc65f/A"
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 20}, {lab: unit_shift(5.0)})
    res = SC.run(stage(tmp_path, fields, key, placements, r1, r2))
    row = section_row(res, "sec_a", lab)
    assert row["assessable"] == "yes" and row["n_fields_both"] == 20
    assert row["median_um"] == pytest.approx(5.0, abs=1e-3) and row["p90_um"] == pytest.approx(5.0, abs=1e-3)
    assert row["median_reader_1_um"] == pytest.approx(5.0, abs=1e-3)
    assert row["landmark_class"] == "landmark_contradicted"
    ex = section_row(res, "sec_a", "explorer")
    assert ex["median_um"] == pytest.approx(0.0, abs=1e-3) and ex["landmark_class"] == "landmark_confirmed"


def test_reader_pair_with_known_disagreement(tmp_path):
    lab = "tissuetie/c936bc65f/A"
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 20}, {lab: np.zeros(2)}, reader_noise=(3.0, 4.0))
    res = SC.run(stage(tmp_path, fields, key, placements, r1, r2))
    d = [float(r["reader_disagreement_um"]) for r in res["landmarks"] if r["section"] == "sec_a"]
    assert len(d) == 20 and np.allclose(d, 5.0, atol=1e-3)
    row = section_row(res, "sec_a", lab)
    assert row["median_reader_1_um"] == pytest.approx(0.0, abs=1e-3)
    assert row["median_reader_2_um"] == pytest.approx(5.0, abs=1e-3)
    assert row["median_um"] == pytest.approx(2.5, abs=1e-3)
    s = [r for r in res["summary"] if r["outcome"] == 3 and "reader disagreement under" in r["item"]][0]
    assert s["value"] == pytest.approx(5.0, abs=1e-3)


def test_practice_fields_are_never_scored(tmp_path):
    lab = "tissuetie/c936bc65f/A"
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 16}, {lab: unit_shift(1.0)}, n_extra_practice=4)
    res = SC.run(stage(tmp_path, fields, key, placements, r1, r2))
    assert len(res["landmarks"]) == 16
    assert all(r["section"] == "sec_a" for r in res["landmarks"])


def test_fifteen_field_rule(tmp_path):
    lab = "tissuetie/c936bc65f/A"
    shifts = {lab: {"sec_a": [unit_shift(1.0)] * 15, "sec_b": [unit_shift(1.0)] * 15}}
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 15, "sec_b": 15}, shifts)
    skip = {f["field_id"] for f in fields if f["section"] == "sec_b"}
    skip = set(sorted(skip)[:1])
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 15, "sec_b": 15}, shifts, skip=skip)
    res = SC.run(stage(tmp_path, fields, key, placements, r1, r2))
    a, b = section_row(res, "sec_a", lab), section_row(res, "sec_b", lab)
    assert a["n_fields_both"] == 15 and a["assessable"] == "yes" and a["landmark_class"] == "landmark_confirmed"
    assert b["n_fields_both"] == 14 and b["assessable"] == "no" and b["landmark_class"] == "not_assessable" and b.get("median_um") is None


def test_three_classes_follow_the_design(tmp_path):
    lab = "tissuetie/c936bc65f/A"
    confirmed = [unit_shift(1.0)] * 20
    contradicted = [unit_shift(4.0)] * 20
    undecided = [unit_shift(1.0)] * 17 + [unit_shift(4.0)] * 3
    shifts = {lab: {"sec_a": confirmed, "sec_b": contradicted, "sec_c": undecided}}
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 20, "sec_b": 20, "sec_c": 20}, shifts)
    res = SC.run(stage(tmp_path, fields, key, placements, r1, r2))
    got = {s: section_row(res, s, lab)["landmark_class"] for s in SECTIONS}
    assert got == {"sec_a": "landmark_confirmed", "sec_b": "landmark_contradicted", "sec_c": "not_decided"}
    c = section_row(res, "sec_c", lab)
    assert c["median_um"] == pytest.approx(1.0, abs=1e-3) and c["p90_um"] == pytest.approx(4.0, abs=1e-3)
    assert section_row(res, "sec_a", lab)["reference_class"] == "within_3"
    assert section_row(res, "sec_c", lab)["reference_class"] == "3_to_28"
    assert section_row(res, "sec_c", lab)["near_limit"] == "yes"


def test_classification_boundaries():
    assert SC.classify(15, 1.0, 3.0) == "landmark_confirmed"
    assert SC.classify(15, 1.0, 3.01) == "not_decided"
    assert SC.classify(15, 3.01, 5.0) == "landmark_contradicted"
    assert SC.classify(14, 0.1, 0.2) == "not_assessable"
    assert SC.reference_class(28.0) == "3_to_28" and SC.reference_class(28.1) == "beyond_28"


def test_control_labels_are_scored_apart_from_placements(tmp_path):
    lab = "tissuetie/c936bc65f/A+translate5"
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 20}, {lab: unit_shift(5.0)})
    res = SC.run(stage(tmp_path, fields, key, placements, r1, r2))
    assert section_row(res, "sec_a", lab)["kind"] == "control"
    names = {r["item"] for r in res["summary"] if r["outcome"] == 6}
    assert "landmark_contradicted" in names
    assert not any(r["outcome"] == 5 and r["scope"] == lab for r in res["summary"])


def test_scoring_refuses_without_the_written_hashes(tmp_path):
    lab = "tissuetie/c936bc65f/A"
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 16}, {lab: np.zeros(2)})
    paths = stage(tmp_path, fields, key, placements, r1, r2, readme_hashes=False)
    with pytest.raises(SystemExit, match="SHA-256"):
        SC.run(paths)
    paths = stage(tmp_path, fields, key, placements, r1, r2)
    Path(paths["readers"]["reader_2"]).write_text(Path(paths["readers"]["reader_2"]).read_text() + "\n")
    with pytest.raises(SystemExit, match="does not match"):
        SC.run(paths)
    paths = stage(tmp_path, fields, key, placements, r1, r2)
    os.remove(paths["readers"]["reader_1"])
    with pytest.raises(SystemExit, match="missing"):
        SC.run(paths)


def test_scoring_refuses_incomplete_reader_files(tmp_path):
    lab = "tissuetie/c936bc65f/A"
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 16}, {lab: np.zeros(2)})
    with pytest.raises(SystemExit, match="missing"):
        SC.run(stage(tmp_path, fields, key, placements, r1[:-1], r2))
    r1[0]["he_x"] = ""
    with pytest.raises(SystemExit, match="neither skipped"):
        SC.run(stage(tmp_path, fields, key, placements, r1, r2))


def test_kit_orders_differ_between_readers_and_hide_everything(tmp_path):
    crops = tmp_path / "crops"
    crops.mkdir()
    public = []
    for i in range(30):
        fid = ("p" if i < 6 else "f") + hashlib.sha256(str(i).encode()).hexdigest()[:8]
        for suffix in ("dapi", "he"):
            (crops / f"{fid}_{suffix}.png").write_bytes(b"\x89PNG")
        public.append({"id": fid, "practice": i < 6, "dapi": {"file": f"crops/{fid}_dapi.png", "w": 256, "h": 256}, "he": {"file": f"crops/{fid}_he.png", "w": 384, "h": 384},
                       "ring": {"x": 128.0, "y": 128.0, "r": 21.0}, "px_um": 0.25})
    orders = {}
    for r in K.READERS:
        kit, archive, n = K.build_kit(r, public, str(crops), str(tmp_path))
        text = (Path(kit) / f"fields_{r}.js").read_text()
        orders[r] = [f["id"] for f in json.loads(text[text.index("{"):text.rindex("}") + 1])["fields"]]
        assert n == 30 and os.path.exists(archive)
        blob = "\n".join(p.read_text(errors="ignore") for p in Path(kit).rglob("*") if p.suffix in (".html", ".js", ".md"))
        blob += "\n".join(p.name for p in Path(kit).rglob("*"))
        for word in SECTIONS + ["liver", "kidney", "colon", "lung", "pancreas", "tissuetie", "xenium", "visium", "nucleus_verified", "residual", "cluster", "/Users", "tool", "tier"]:
            assert not re.search(rf"\b{re.escape(word)}\b", blob, re.I), (r, word)
    assert orders["reader_1"][:6] == orders["reader_2"][:6]
    assert orders["reader_1"][6:] != orders["reader_2"][6:]
    assert sorted(orders["reader_1"]) == sorted(orders["reader_2"])


def test_certificate_counts_use_the_tiers_and_name_the_sections_the_consensus_score_could_not_assess(tmp_path):
    lab = "tissuetie/c936bc65f/A"
    shifts = {lab: {"sec_a": [unit_shift(1.0)] * 20, "sec_b": [unit_shift(4.0)] * 20, "sec_c": [unit_shift(1.0)] * 20}}
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 20, "sec_b": 20, "sec_c": 20}, shifts)
    paths = stage(tmp_path, fields, key, placements, r1, r2)
    write(tmp_path / "tiers.tsv", ["section", "start", "tier", "eligible"], [
        {"section": "sec_a", "start": "A", "tier": "nucleus_verified", "eligible": "yes"},
        {"section": "sec_b", "start": "A", "tier": "nucleus_verified", "eligible": "yes"},
        {"section": "sec_c", "start": "A", "tier": "nucleus_verified", "eligible": "no"}])
    paths["tiers"] = str(tmp_path / "tiers.tsv")
    res = SC.run(paths)
    rows = {r["item"]: r for r in res["summary"] if r["outcome"] == 2 and r["scope"] == "TissueTie start A certificates"}
    assert rows["landmark_confirmed"]["numerator"] == 2 and rows["landmark_confirmed"]["denominator"] == 3
    assert rows["landmark_contradicted"]["numerator"] == 1 and rows["landmark_contradicted"]["note"] == "sec_b"
    assert "sec_c: not assessable by the Consensus score" in rows


def explorer_affine():
    return G.explorer_layer_um_to_image_um(vendor_matrix(), HE_UM)


def with_affine(row, A_):
    for name, v in zip(A.AFFINE_COLUMNS, np.asarray(A_, float).ravel()):
        row[name] = repr(float(v))
    return row


def blank_affine(row):
    for name in A.AFFINE_COLUMNS:
        row[name] = ""
    return row


def sections_of(res, key="sections"):
    return {(r["section"], r["label"]): r for r in res[key]}


def test_two_readers_whose_errors_cancel_are_reported_separately(tmp_path):
    lab = "tissuetie/c936bc65f/A"
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 20}, {lab: np.zeros(2)}, reader_noise=(-2.5, 0.0), reader_noise_1=(2.5, 0.0))
    res = SC.run(stage(tmp_path, fields, key, placements, r1, r2))
    row = section_row(res, "sec_a", lab)
    assert row["median_um"] == pytest.approx(0.0, abs=5e-3) and row["p90_um"] == pytest.approx(0.0, abs=5e-3)
    assert row["landmark_class"] == "landmark_confirmed"
    assert row["own_median_reader_1_um"] == pytest.approx(2.5, abs=5e-3) and row["own_p90_reader_1_um"] == pytest.approx(2.5, abs=5e-3)
    assert row["own_median_reader_2_um"] == pytest.approx(2.5, abs=5e-3) and row["own_p90_reader_2_um"] == pytest.approx(2.5, abs=5e-3)
    assert row["n_marked_reader_1"] == 20 and row["n_marked_reader_2"] == 20
    rd = next(r for r in res["readers"] if r["section"] == "sec_a" and r["stratum"] == "all")
    assert rd["disagreement_median_um"] == pytest.approx(5.0, abs=5e-3) and rd["disagreement_p90_um"] == pytest.approx(5.0, abs=5e-3)


def test_own_reader_statistics_use_every_field_that_reader_marked(tmp_path):
    lab = "tissuetie/c936bc65f/A"
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 20}, {lab: np.zeros(2)}, reader_noise=(1.0, 0.0))
    skip = {f["field_id"] for f in fields if f["section"] == "sec_a"}
    skip = set(sorted(skip)[:6])
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 20}, {lab: np.zeros(2)}, reader_noise=(1.0, 0.0), skip=skip)
    res = SC.run(stage(tmp_path, fields, key, placements, r1, r2))
    row = section_row(res, "sec_a", lab)
    assert row["n_fields_both"] == 14 and row["assessable"] == "no"
    assert row["n_marked_reader_1"] == 14 and row["n_marked_reader_2"] == 20
    assert row["own_median_reader_2_um"] == pytest.approx(1.0, abs=5e-3)
    assert row["own_median_reader_1_um"] == pytest.approx(0.0, abs=5e-3)
    rd = next(r for r in res["readers"] if r["section"] == "sec_a" and r["stratum"] == "all")
    assert rd["n_offered"] == 20 and rd["n_joint"] == 14 and rd["n_skipped_reader_1"] == 6 and rd["n_skipped_reader_2"] == 0
    assert rd["skip_ambiguous_reader_1"] == 6 and rd["skip_not_found_in_he_reader_1"] == 0
    assert rd["n_skipped_both"] == 0 and rd["n_skipped_either"] == 6


def test_strata_are_counted_offered_marked_and_flagged_when_thin(tmp_path):
    lab = "tissuetie/c936bc65f/A"
    shifts = {lab: {"sec_a": [unit_shift(1.0 if i % 4 != 3 else 6.0) for i in range(20)], "sec_b": [unit_shift(1.0)] * 8}}
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 20, "sec_b": 8}, shifts)
    unm = [f["field_id"] for f in fields if f["section"] == "sec_a" and f["stratum"] == "unmeasured"]
    thin = {f["field_id"] for f in fields if f["section"] == "sec_b" and f["stratum"] == "report"}
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 20, "sec_b": 8}, shifts, skip=set(unm[:2]) | thin, skip_2=set(unm[:1]), skip_reason="not_found_in_he")
    res = SC.run(stage(tmp_path, fields, key, placements, r1, r2))
    rd = {(r["section"], r["stratum"]): r for r in res["readers"]}
    for st in F.STRATA:
        assert rd[("sec_a", st)]["n_offered"] == 5
    u = rd[("sec_a", "unmeasured")]
    assert u["n_marked_reader_1"] == 3 and u["n_marked_reader_2"] == 4 and u["n_joint"] == 3 and u["skip_not_found_in_he_reader_1"] == 2 and u["n_skipped_both"] == 1
    assert u["evidence"] == "ok"
    assert rd[("sec_b", "report")]["n_joint"] == 0 and rd[("sec_b", "report")]["evidence"].startswith("gap")
    assert rd[("sec_a", "report")]["quota"] == F.QUOTA and rd[("sec_a", "report")]["shortfall"] == F.QUOTA - 5
    st = {(r["section"], r["stratum"], r["label"]): r for r in res["strata"]}
    assert st[("sec_a", "fit", lab)]["median_um"] == pytest.approx(1.0, abs=5e-3)
    assert st[("sec_a", "unmeasured", lab)]["median_um"] == pytest.approx(6.0, abs=5e-3)
    assert st[("sec_a", "unmeasured", lab)]["n_above_3um"] == 3
    assert st[("sec_b", "report", lab)]["n_joint"] == 0 and st[("sec_b", "report", lab)]["evidence"].startswith("gap")
    pooled = st[("all", "unmeasured", lab)]
    assert pooled["n_offered"] == 5 + 2 and pooled["n_joint"] == 3 + 2
    assert st[("all", "all", lab)]["n_joint"] == 20 - 2 + 8 - 2 - 0
    diff = [r for r in res["summary"] if r["outcome"] == 4 and "unmeasured minus report" in r["item"] and r["scope"] == f"{lab}"]
    assert diff and diff[0]["value"] == pytest.approx(5.0, abs=5e-3) and diff[0]["numerator"] == 1
    notes = [r for r in res["summary"] if r["outcome"] == "notes"]
    assert any("stratified sample" in r["note"] and "not an area-weighted" in r["note"] for r in notes)


def test_known_error_controls_have_the_same_statistics_per_section_and_stratum(tmp_path):
    lab = "tissuetie/c936bc65f/A+translate30"
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 20, "sec_b": 20}, {lab: unit_shift(30.0)})
    res = SC.run(stage(tmp_path, fields, key, placements, r1, r2))
    for s in ("sec_a", "sec_b"):
        row = section_row(res, s, lab)
        assert row["kind"] == "control" and row["median_um"] == pytest.approx(30.0, abs=5e-3) and row["p90_um"] == pytest.approx(30.0, abs=5e-3)
        assert row["median_reader_1_um"] == pytest.approx(30.0, abs=5e-3) and row["own_p90_reader_2_um"] == pytest.approx(30.0, abs=5e-3)
        assert row["landmark_class"] == "landmark_contradicted" and row["reference_class"] == "beyond_28"
    assert all(r["kind"] == "control" for r in res["strata"] if r["label"] == lab)
    assert {r["stratum"] for r in res["strata"] if r["label"] == lab and r["section"] == "sec_a"} == set(F.STRATA) | {"all"}


def test_undecided_is_never_counted_as_confirmed(tmp_path):
    lab = "tissuetie/c936bc65f/A"
    shifts = {lab: {"sec_a": [unit_shift(1.0)] * 20, "sec_b": [unit_shift(1.0)] * 17 + [unit_shift(4.0)] * 3, "sec_c": [unit_shift(4.0)] * 20}}
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 20, "sec_b": 20, "sec_c": 20}, shifts)
    paths = stage(tmp_path, fields, key, placements, r1, r2)
    write(tmp_path / "tiers.tsv", ["section", "start", "tier", "eligible"], [{"section": s, "start": "A", "tier": "nucleus_verified", "eligible": "yes"} for s in SECTIONS])
    paths["tiers"] = str(tmp_path / "tiers.tsv")
    res = SC.run(paths)
    rows = {r["item"]: r for r in res["summary"] if r["outcome"] == 2 and r["scope"] == "TissueTie start A certificates"}
    assert (rows["landmark_confirmed"]["numerator"], rows["not_decided"]["numerator"], rows["landmark_contradicted"]["numerator"], rows["not_assessable"]["numerator"]) == (1, 1, 1, 0)
    assert rows["not_decided"]["note"] == "sec_b" and rows["landmark_confirmed"]["note"] == "sec_a"
    assert sum(rows[c]["numerator"] for c in rows if c != "nucleus_verified certificates") == 3


def test_the_scored_mapping_is_recorded_and_the_matched_analysis_scores_the_stored_affine(tmp_path):
    valis, cvs, pha = "valis/default/A", "cv_sift/default/A", "pharaoh/default/A"
    shifts = {valis: unit_shift(8.0), cvs: unit_shift(2.0), pha: unit_shift(1.0)}
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 20}, shifts)
    maps = default_mappings(fields, placements)
    for m in maps:
        if m["label"] == valis:
            m["v7_matrix_source"] = "affine fitted to mapped_aux.npy: the tool's global affine stage"
        if m["label"] == cvs:
            m["scored_stage"] = "matrix_um"
            sh = unit_shift(2.0)
            with_affine(m, np.hstack([explorer_affine()[:, :2], (explorer_affine()[:, 2] + sh)[:, None]]))
        if m["label"] == pha:
            m.update(scored_stage="matrix_um_homography", v7_status="excluded_projective", v7_reason="the stored matrix is a homography (projective term 1e-07)")
            blank_affine(m)
    res = SC.run(stage(tmp_path, fields, key, placements, r1, r2, mappings=maps))
    s, mt = sections_of(res), sections_of(res, "sections_matched")
    assert s[("sec_a", valis)]["median_um"] == pytest.approx(8.0, abs=5e-3) and s[("sec_a", valis)]["scored_stage"] == "final_mapping_sampled"
    assert s[("sec_a", valis)]["analysis"] == "scored_as_stored"
    assert s[("sec_a", pha)]["scored_stage"] == "matrix_um_homography"
    assert mt[("sec_a", valis)]["median_um"] == pytest.approx(0.0, abs=5e-3) and mt[("sec_a", valis)]["analysis"] == "v7_stored_affine"
    assert mt[("sec_a", valis)]["landmark_class"] == "landmark_confirmed" and s[("sec_a", valis)]["landmark_class"] == "landmark_contradicted"
    assert mt[("sec_a", cvs)]["median_um"] == pytest.approx(2.0, abs=5e-3)
    assert ("sec_a", pha) not in mt
    links = {r["label"]: r for r in res["matched_cells"]}
    assert links[valis]["matched"] == "yes" and float(links[valis]["stored_p90_um"]) == pytest.approx(8.0, abs=5e-3) and float(links[valis]["v7_affine_p90_um"]) == pytest.approx(0.0, abs=5e-3)
    assert links[valis]["stored_landmark_class"] == "landmark_contradicted" and links[valis]["v7_affine_landmark_class"] == "landmark_confirmed"
    assert links[pha]["matched"] == "no" and "homography" in links[pha]["exclusion_reason"] and links[pha]["v8_scored_stage"] == "matrix_um_homography"
    summ = {(r["scope"], r["item"]): r for r in res["summary"] if r["outcome"] == "matched"}
    assert summ[("V7 tool cells", "status ok in V7")]["numerator"] == 3
    assert summ[("V7 tool cells", "matched: the V7 stored affine scored at the landmarks")]["numerator"] == 2
    assert summ[("V7 tool cells", "excluded: excluded_projective")]["numerator"] == 1
    mp = {(r["scope"], r["item"]): r for r in res["summary"] if r["outcome"] == "mapping"}
    assert any(k[1] == "final_mapping_sampled" and k[0] == "valis start A" for k in mp)


def test_matched_rows_are_excluded_when_v7_has_no_cell_or_the_stored_affine_source_differs(tmp_path):
    a, b, c = "elastix/recommended/A", "wsireg/default/A", "palom/default/A"
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 20}, {a: unit_shift(1.0), b: unit_shift(1.0), c: unit_shift(1.0)})
    maps = default_mappings(fields, placements)
    v7 = default_v7(maps)
    for r in v7:
        if r["tool_id"] == "elastix":
            r["status"], r["reason"] = "not_expressible", "no global matrix and no stored mapped points"
        if r["tool_id"] == "wsireg":
            r["matrix_source"] = "affine fitted to mapped.npy"
    res = SC.run(stage(tmp_path, fields, key, placements, r1, r2, mappings=maps, v7=v7))
    links = {r["label"]: r for r in res["matched_cells"]}
    assert links[a]["matched"] == "no" and "V7 status not_expressible" in links[a]["exclusion_reason"]
    assert links[b]["matched"] == "no" and "differs" in links[b]["exclusion_reason"]
    assert links[c]["matched"] == "yes"
    assert {r["label"] for r in res["sections_matched"]} == {c, "explorer"}


def test_scoring_refuses_a_placement_with_no_mapping_record(tmp_path):
    lab = "valis/default/A"
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 16}, {lab: np.zeros(2)})
    maps = [m for m in default_mappings(fields, placements) if m["label"] != lab]
    with pytest.raises(SystemExit, match="mapping record"):
        SC.run(stage(tmp_path, fields, key, placements, r1, r2, mappings=maps))


def test_freeze_is_recorded_before_scoring_and_checks_both_files(tmp_path):
    lab = "tissuetie/c936bc65f/A"
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 16}, {lab: np.zeros(2)})
    paths = stage(tmp_path, fields, key, placements, r1, r2)
    res = SC.run(paths)
    frozen = {r["reader"]: r for r in rows_of(os.path.join(paths["out"], "V8_freeze.tsv"))}
    assert frozen["reader_1"]["sha256"] == SC.sha256_file(paths["readers"]["reader_1"]) and frozen["reader_2"]["sha256"] == SC.sha256_file(paths["readers"]["reader_2"])
    assert {r["reader"] for r in res["freeze"]} == {"reader_1", "reader_2"}
    paths = stage(tmp_path, fields, key, placements, r1, r2)
    text = Path(paths["readme"]).read_text().splitlines()
    Path(paths["readme"]).write_text("\n".join(text[:-1]))
    with pytest.raises(SystemExit, match="SHA-256 of V8_reader_2"):
        SC.run(paths)
    paths = stage(tmp_path, fields, key, placements, r1, r2)
    os.remove(paths["readers"]["reader_2"])
    with pytest.raises(SystemExit, match="missing"):
        SC.run(paths)
    paths = stage(tmp_path, fields, key, placements, r1, r2)
    Path(paths["readme"]).write_text(Path(paths["readme"]).read_text() + f"\n| V8_reader_1.tsv | {'0' * 64} |\n")
    with pytest.raises(SystemExit, match="two different"):
        SC.run(paths)


def test_a_reader_file_changed_while_scoring_is_refused(tmp_path, monkeypatch):
    lab = "tissuetie/c936bc65f/A"
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 16}, {lab: np.zeros(2)})
    paths = stage(tmp_path, fields, key, placements, r1, r2)
    original = SC.score_fields

    def tamper(*a, **k):
        Path(paths["readers"]["reader_2"]).write_text(Path(paths["readers"]["reader_2"]).read_text() + "\n")
        return original(*a, **k)

    monkeypatch.setattr(SC, "score_fields", tamper)
    with pytest.raises(SystemExit, match="changed while"):
        SC.run(paths)
    assert not os.path.exists(os.path.join(paths["out"], "V8_sections.tsv"))


def test_the_readme_with_the_hashes_must_be_committed(tmp_path):
    import subprocess
    lab = "tissuetie/c936bc65f/A"
    fields, key, placements, r1, r2 = make_dataset(tmp_path, {"sec_a": 16}, {lab: np.zeros(2)})
    paths = stage(tmp_path, fields, key, placements, r1, r2)
    git = lambda *a: subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.org", *a], check=True, capture_output=True)
    git("init")
    with pytest.raises(SystemExit, match="not committed"):
        SC.run(paths)
    git("add", "README.md")
    git("commit", "-m", "hashes")
    res = SC.run(paths)
    assert res["freeze"][0]["readme_commit"] != ""
    Path(paths["readme"]).write_text(Path(paths["readme"]).read_text() + "\n")
    with pytest.raises(SystemExit, match="not committed"):
        SC.run(paths)


def run_folder(root, name, matrix_um=None, mapped_aux=None, mapped=None, base=None, n=400):
    rdir = Path(root) / name
    rdir.mkdir(parents=True)
    rng = np.random.default_rng(5)
    layer = rng.uniform(0, 2000, (n, 2))
    res = {"status": "ok", "matrix_um": None if matrix_um is None else np.asarray(matrix_um, float).tolist()}
    json.dump(res, open(rdir / "result.json", "w"))
    json.dump({"base_um": None if base is None else np.asarray(base, float).tolist()}, open(rdir / "inputs_run.json", "w"))
    np.save(rdir / "layer_raw.npy", layer)
    if mapped_aux is not None:
        np.save(rdir / "mapped_aux.npy", mapped_aux(layer))
    if mapped is not None:
        np.save(rdir / "mapped.npy", mapped(layer))
    return str(rdir), res, layer


AFF = np.array([[1.0, 0.02, 30.0], [-0.02, 1.0, -12.0]])
AFF2 = np.array([[0.999, 0.0, 5.0], [0.0, 0.999, 7.0]])


def apply_aff(M, xy):
    return xy @ M[:, :2].T + M[:, 2]


def test_v7_affine_is_derived_as_v7_did(tmp_path):
    rdir, res, layer = run_folder(tmp_path, "a", matrix_um=np.vstack([AFF, [0, 0, 1]]))
    d = A.derive(rdir, res, json.load(open(rdir + "/inputs_run.json")), layer, "A")
    assert d["matrix_source"] == "matrix_um" and np.allclose(d["matrix"], AFF)
    base = np.vstack([AFF2, [0, 0, 1]])
    rdir, res, layer = run_folder(tmp_path, "b", matrix_um=np.vstack([AFF, [0, 0, 1]]), base=base)
    d = A.derive(rdir, res, json.load(open(rdir + "/inputs_run.json")), layer, "B")
    assert d["matrix_source"] == "matrix_um composed with the start-B base" and np.allclose(d["matrix"], (np.vstack([AFF, [0, 0, 1]]) @ base)[:2])
    rdir, res, layer = run_folder(tmp_path, "c", matrix_um=[[1, 0, 0], [0, 1, 0], [1e-6, 0, 1]])
    d = A.derive(rdir, res, json.load(open(rdir + "/inputs_run.json")), layer, "A")
    assert d["matrix"] is None and "homography" in d["reason"] and A.status_of(d) == "excluded_projective"
    curved = lambda L: apply_aff(AFF, L) + np.c_[3.0 * np.sin(L[:, 1] / 150.0), np.zeros(len(L))]
    rdir, res, layer = run_folder(tmp_path, "d", mapped_aux=lambda L: apply_aff(AFF, L), mapped=curved)
    d = A.derive(rdir, res, json.load(open(rdir + "/inputs_run.json")), layer, "A")
    assert d["matrix_source"] == "affine fitted to mapped_aux.npy: the tool's global affine stage" and np.allclose(d["matrix"], AFF, atol=1e-6)
    rdir, res, layer = run_folder(tmp_path, "e", mapped=curved)
    d = A.derive(rdir, res, json.load(open(rdir + "/inputs_run.json")), layer, "A")
    assert d["matrix"] is None and "not an affine map" in d["reason"] and A.status_of(d) == "excluded_non_affine"
    rdir, res, layer = run_folder(tmp_path, "f")
    d = A.derive(rdir, res, json.load(open(rdir + "/inputs_run.json")), layer, "A")
    assert d["matrix"] is None and A.status_of(d) == "excluded_no_matrix"


def test_extract_records_which_mapping_the_comparator_scorer_would_use_beside_the_v7_affine(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks" / "comparators" / "common"))
    S = importlib.import_module("indep_score")
    work = tmp_path / "work"
    sec_id = "sec_a"
    curved = lambda L: apply_aff(AFF, L) + np.c_[4.0 * np.sin(L[:, 1] / 150.0), np.zeros(len(L))]
    cells = {"valis/default/A": dict(mapped_aux=lambda L: apply_aff(AFF, L), mapped=curved), "cv_sift/default/A": dict(matrix_um=np.vstack([AFF, [0, 0, 1]])),
             "pharaoh/default/A": dict(matrix_um=[[1, 0, 0], [0, 1, 0], [1e-6, 0, 1]])}
    layers = {}
    for lab, kw in cells.items():
        tool, setting, start = lab.split("/")
        d = work / "runs" / "v6x" / tool / setting / start / "none"
        rdir, res, layer = run_folder(d, sec_id, **kw)
        layers[lab] = layer
    nuclei = np.random.default_rng(1).uniform(0, 2000, (300, 2))
    wmap = [{"x": i, "y": j, "state": "measured", "set": "fit"} for i in range(4) for j in range(4)]
    sec = {"section": sec_id, "centroids": nuclei, "vendor": vendor_matrix(), "he_um": HE_UM, "M_A": AFF, "window_map": wmap}
    rows = {r["label"]: r for r in X.mappings_for(sec, S, str(work))}
    v = rows["valis/default/A"]
    assert v["scored_stage"] == "final_mapping_sampled" and v["v7_status"] == "expressible" and v["v7_matrix_source"] == "affine fitted to mapped_aux.npy: the tool's global affine stage"
    assert np.allclose([float(v[c]) for c in A.AFFINE_COLUMNS], AFF.ravel(), atol=1e-6)
    assert float(v["scored_vs_v7_p90_um"]) > 1.0
    c = rows["cv_sift/default/A"]
    assert c["scored_stage"] == "matrix_um" and c["v7_status"] == "expressible" and float(c["scored_vs_v7_max_um"]) < 1e-6
    p = rows["pharaoh/default/A"]
    assert p["scored_stage"] == "matrix_um_homography" and p["v7_status"] == "excluded_projective" and p["a11"] == ""
    e = rows["explorer"]
    assert e["scored_stage"] == "vendor_matrix" and e["v7_matrix_source"] == A.EXPLORER_SOURCE and float(e["a11"]) == pytest.approx(explorer_affine()[0, 0])
    t = rows[f"tissuetie/{F.WHEEL}/A+translate5"]
    assert t["v7_status"] == "not_a_v7_cell" and t["scored_stage"] == "control_on_stored_affine"
