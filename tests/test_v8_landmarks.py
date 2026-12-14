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


def make_dataset(tmp_path, per_section, shift_by_label, reader_noise=(0.0, 0.0), skip=(), n_extra_practice=2):
    rng = np.random.default_rng(3)
    V = vendor_matrix()
    explorer = G.explorer_layer_um_to_image_um(V, HE_UM)
    fields, key, placements, r1, r2 = [], [], [], [], []
    labels = {"explorer": ("explorer", "", "", "exact")}
    for lab in shift_by_label:
        labels[lab] = ("tissuetie", "c936bc65f", lab.rsplit("/", 1)[1], "exact")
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
            h_click = np.linalg.solve(he_aff[:, :2], h_native - he_aff[:, 2])
            noise1 = np.zeros(2)
            noise2 = np.asarray(reader_noise) / HE_UM
            h2 = np.linalg.solve(he_aff[:, :2], h_native + noise2 - he_aff[:, 2])
            if fid in skip:
                r1.append(reader_row("reader_1", fid, cohort == "practice", skipped="ambiguous"))
            else:
                r1.append(reader_row("reader_1", fid, cohort == "practice", d_click, h_click))
            r2.append(reader_row("reader_2", fid, cohort == "practice", d_click, h2))
    return fields, key, placements, r1, r2


def write(path, columns, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def stage(tmp_path, fields, key, placements, r1, r2, readme_hashes=True):
    d = tmp_path
    write(d / "fields.tsv", F.FIELD_COLUMNS, fields)
    write(d / "key.tsv", list(key[0].keys()), key)
    write(d / "placements.tsv", X.PLACEMENT_COLUMNS, placements)
    write(d / "r1.tsv", SC.READER_COLUMNS, r1)
    write(d / "r2.tsv", SC.READER_COLUMNS, r2)
    lines = ["# README", ""]
    if readme_hashes:
        lines += [f"| V8_reader_1.tsv | {SC.sha256_file(d / 'r1.tsv')} |", f"| V8_reader_2.tsv | {SC.sha256_file(d / 'r2.tsv')} |"]
    (d / "README.md").write_text("\n".join(lines))
    return {"readme": str(d / "README.md"), "fields": str(d / "fields.tsv"), "readers": {"reader_1": str(d / "r1.tsv"), "reader_2": str(d / "r2.tsv")}, "key": str(d / "key.tsv"),
            "placements": str(d / "placements.tsv"), "tiers": str(d / "none.tsv"), "runs": str(d / "none2.tsv"), "out": str(d / "out")}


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
