import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import tifffile
from PIL import Image

from tissuetie import export, project
from tissuetie.apply import PENDING_FLAG, ApplyError, apply_table, detect_columns, forward_points, inverse_points
from tissuetie.cli import main
from tissuetie.inputs import InputError, read_molecular
from tissuetie.propose import readers
from tissuetie.propose import supplied as sup
from tissuetie.pyramid import PixelSizeError, Pyramid, _rgb, measured_um_per_px, pixel_sizes, read_plain

REAL_EXPLORER = {
    "breast_rep1 (Xenium-1.0.1)": ([[1.7125010585876286, 0.008345081015717404, -10397.19948741904],
                                    [0.008345081015717404, -1.7125010585876286, 37211.538978661185], [0, 0, 1]], 0.363788),
    "breast_5k (xenium-3.0.0.15)": ([[0.011071028838929093, 1.2895790134339569, 807.9788953065927],
                                     [-1.2895790134339569, 0.011071028838929093, 73097.655174759], [0, 0, 1]], 0.2738203868320181),
    "crc_io (xenium-2.0.0.10)": ([[0.0009929413326928717, 1.2881907597727145, -1524.452704098927],
                                  [-1.2881907597727145, 0.0009929413326928717, 23710.932154560887], [0, 0, 1]], 0.2737729542718462),
}
BREAST_REP1_CELLS = pd.DataFrame({"cell_id": [1, 2, 3, 4, 5, 6],
                                  "x_centroid": [847.259912, 826.341995, 848.766919, 824.228409, 841.357538, 848.022235],
                                  "y_centroid": [326.191365, 328.031830, 331.743187, 334.252643, 332.242505, 336.573956],
                                  "transcript_counts": 1})
BREAST_REP1_HE_PX = (30786, 24241)
XENIUM_PX = 0.2125


def _record(matrix_px, he_um):
    cand = sup.explorer_candidates(np.asarray(matrix_px, float), XENIUM_PX, he_um)[0]
    return cand.transform


def test_explorer_matrix_written_maps_he_pixels_to_fixed_pixels():
    th = np.deg2rad(2.0)
    M = np.eye(3)
    M[:2, :2] = [[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]]
    M[:2, 2] = [1500.0, -900.0]
    fixed_um, he_um = 0.2125, 0.25
    P = export.explorer_matrix({"matrix": M.tolist()}, he_um, fixed_um)
    layer_um = np.array([[1000.0, 1000.0], [5000.0, 2000.0]])
    he_px = (layer_um @ M[:2, :2].T + M[:2, 2]) / he_um
    got = (P @ np.c_[he_px, np.ones(2)].T).T[:, :2]
    assert np.allclose(got, layer_um / fixed_um, atol=1e-6)


@pytest.mark.parametrize("name", list(REAL_EXPLORER))
def test_a_real_explorer_matrix_maps_he_pixels_to_xenium_pixels_and_round_trips(name, tmp_path):
    m, he_um = REAL_EXPLORER[name]
    m = np.asarray(m, float)
    assert np.sqrt(abs(np.linalg.det(m[:2, :2]))) * XENIUM_PX == pytest.approx(he_um, rel=0.005)
    rec = _record(m, he_um)
    layer_um = np.array([[847.26, 326.19], [2500.0, 1800.0], [6000.0, 4000.0]])
    he_px_vendor = (np.linalg.inv(m) @ np.c_[layer_um / XENIUM_PX, np.ones(3)].T).T[:, :2]
    ours = (np.c_[layer_um, np.ones(3)] @ np.asarray(rec["matrix"]).T)[:, :2] / he_um
    assert np.allclose(ours, he_px_vendor, atol=1e-6)
    path = tmp_path / "he_imagealignment.csv"
    readers.write_explorer_matrix(path, export.explorer_matrix(rec, he_um, XENIUM_PX))
    assert np.allclose(readers.read_explorer_matrix(path), m, atol=1e-6)
    back = _record(readers.read_explorer_matrix(path), he_um)
    assert np.allclose(back["matrix"], rec["matrix"], atol=1e-6)


def test_the_real_breast_rep1_cells_land_inside_the_he_image_only_under_the_verified_reading():
    m, he_um = REAL_EXPLORER["breast_rep1 (Xenium-1.0.1)"]
    m = np.asarray(m, float)
    xen_px = BREAST_REP1_CELLS[["x_centroid", "y_centroid"]].to_numpy() / XENIUM_PX
    right = (np.linalg.inv(m) @ np.c_[xen_px, np.ones(len(xen_px))].T).T[:, :2]
    wrong = (m @ np.c_[xen_px, np.ones(len(xen_px))].T).T[:, :2]
    inside = lambda p: ((p >= 0).all(axis=1) & (p[:, 0] < BREAST_REP1_HE_PX[0]) & (p[:, 1] < BREAST_REP1_HE_PX[1]))
    assert inside(right).all() and not inside(wrong).any()
    layer_um = BREAST_REP1_CELLS[["x_centroid", "y_centroid"]].to_numpy()
    ours = (np.c_[layer_um, np.ones(len(layer_um))] @ np.asarray(_record(m, he_um)["matrix"]).T)[:, :2] / he_um
    assert np.allclose(ours, right, atol=1e-6)


def test_keypoints_from_a_real_colorectal_file_give_the_he_pixel_size_it_was_measured_at(tmp_path):
    rows = [[23383.48319318438, 6796.859191120506, 19260.33502682941, 37971.86339160774],
            [15029.370942413561, 5789.722860767078, 20010.959644376853, 31488.865620215114],
            [26826.352274381246, 15247.597137057806, 12717.793421046175, 40682.19980241089],
            [13259.939544717978, 20392.699801716255, 8668.575182276618, 30179.918400138977],
            [7760.1801242375295, 13886.434412208904, 13696.977304663007, 25884.044410421433],
            [29812.200004305512, 7587.003347126998, 18670.329152745122, 42963.4434489314],
            [21604.576842529812, 5759.049129304088, 20059.45600067394, 36590.595138871315],
            [21555.758100030802, 13930.659578976201, 13717.152574547916, 36588.58545818149]]
    path = tmp_path / "he_imagealignment.csv"
    pd.DataFrame(rows, columns=["fixedX", "fixedY", "alignmentX", "alignmentY"]).to_csv(path, index=False)
    out = sup.load(sup.Files(keypoints=path, reference_um_per_px=XENIUM_PX), he_um_per_px=0.2737729542718462)
    assert not [n for n in out.notes if n.startswith(sup.PIXEL_NOTE)]
    wrong = sup.load(sup.Files(keypoints=path, reference_um_per_px=XENIUM_PX), he_um_per_px=0.5)
    note = next(n for n in wrong.notes if n.startswith(sup.PIXEL_NOTE))
    assert "0.2738" in note and "0.5" in note


def test_an_explorer_matrix_that_disagrees_with_the_he_pixel_size_is_reported_with_both_values(tmp_path):
    m, he_um = REAL_EXPLORER["breast_5k (xenium-3.0.0.15)"]
    path = tmp_path / "a.csv"
    readers.write_explorer_matrix(path, np.asarray(m, float))
    ok = sup.load(sup.Files(explorer_alignment=path, reference_um_per_px=XENIUM_PX), he_um_per_px=he_um)
    assert not [n for n in ok.notes if n.startswith(sup.PIXEL_NOTE)]
    bad = sup.load(sup.Files(explorer_alignment=path, reference_um_per_px=XENIUM_PX), he_um_per_px=he_um * 10)
    note = next(n for n in bad.notes if n.startswith(sup.PIXEL_NOTE))
    assert "2.738" in note and "0.274" in note


def _hd_positions(step: float, bin_um: float, um_px: float, rows=40, cols=60):
    return pd.DataFrame([(f"b{r}_{c}", 1, r, c, 1000 + r * bin_um / um_px, 1000 + c * bin_um / um_px)
                         for r in range(rows) for c in range(cols)], columns=readers.POSITION_COLUMNS)


def test_visium_hd_bin_pitch_is_not_taken_as_100_um():
    pos = _hd_positions(1, 2.0, 0.35)
    assert readers.lattice_um_per_px(pos, bin_size_um=2.0) == pytest.approx(0.35, rel=0.01)
    assert readers.lattice_step(pos) == 1


def test_a_square_bin_grid_without_its_bin_size_is_refused_with_the_action():
    with pytest.raises(readers.ReaderError, match="bin size is not known.*scalefactors_json"):
        readers.lattice_um_per_px(_hd_positions(1, 8.0, 0.35))


def test_a_visium_hd_folder_is_read_with_microns_per_pixel_and_disagreement_is_reported(tmp_path):
    spatial = tmp_path / "outs" / "binned_outputs" / "square_008um" / "spatial"
    spatial.mkdir(parents=True)
    _hd_positions(1, 8.0, 0.35).to_parquet(spatial / "tissue_positions.parquet")
    (spatial / "scalefactors_json.json").write_text(json.dumps({
        "spot_diameter_fullres": 22.9, "bin_size_um": 8.0, "microns_per_pixel": 0.35, "tissue_hires_scalef": 0.08,
        "tissue_lowres_scalef": 0.024}))
    mol = read_molecular(spatial.parent)
    assert mol.platform == "visium_hd" and mol.unit == "bins" and mol.layer_um_per_px == pytest.approx(0.35)
    assert np.ptp(mol.xy[:, 0]) == pytest.approx(59 * 8.0, rel=0.01)
    assert not [n for n in mol.notes if n.startswith(sup.PIXEL_NOTE)]
    (spatial / "scalefactors_json.json").write_text(json.dumps({
        "bin_size_um": 8.0, "microns_per_pixel": 0.7, "tissue_hires_scalef": 0.08}))
    mol = read_molecular(spatial.parent)
    assert mol.layer_um_per_px == pytest.approx(0.7)
    assert any("0.7" in n and "0.35" in n for n in mol.notes if n.startswith(sup.PIXEL_NOTE))


def test_the_visium_hd_loupe_file_stores_a_bitfield_and_is_refused_with_the_action(tmp_path):
    path = tmp_path / "alignment_file.json"
    path.write_text(json.dumps({"oligo": "/gD/////////", "spot_metadata": {"bitfield_encoding": "base64", "bin_level": 8},
                                "transform": [[0.2175, -0.00036, 362.2], [0.00034, 0.21777, 721.1], [-8e-8, 9e-8, 1]]}))
    with pytest.raises(readers.ReaderError, match=r"Visium HD, bin level 8.*drop --alignment"):
        readers.read_loupe(path)


def test_sixteen_bit_images_are_scaled_not_saturated():
    a = (np.random.default_rng(0).random((64, 64, 3)) * 60000).astype(np.uint16)
    out = _rgb(a)
    assert (out == 255).mean() < 0.05 and out.dtype == np.uint8
    assert abs(float(out.mean()) - 60000 / 2 / 257) < 3


def test_float_images_in_zero_to_one_are_scaled_to_the_full_range():
    f = np.random.default_rng(0).random((16, 16)).astype(np.float32)
    assert _rgb(f).max() >= 250 and _rgb(f).shape == (16, 16, 3)


def test_rgba_is_flattened_on_white():
    rgba = np.zeros((4, 4, 4), np.uint8)
    rgba[..., :3] = 10
    rgba[:2, :, 3] = 0
    rgba[2:, :, 3] = 255
    out = _rgb(rgba)
    assert (out[:2] == 255).all() and (out[2:] == 10).all()


def test_a_transparent_png_is_flattened_on_white_by_the_plain_reader(tmp_path):
    img = np.zeros((6, 6, 4), np.uint8)
    img[..., 3] = 0
    Image.fromarray(img, "RGBA").save(tmp_path / "t.png")
    arr, _ = read_plain(tmp_path / "t.png")
    assert (arr == 255).all()
    ref, _ = readers.read_image(tmp_path / "t.png")
    assert (ref == 255).all()


def _ome(path, x, y, shape=(300, 400, 3)):
    tifffile.imwrite(path, np.zeros(shape, np.uint8), photometric="rgb", ome=True,
                     metadata={"axes": "YXS", "PhysicalSizeX": x, "PhysicalSizeXUnit": "µm", "PhysicalSizeY": y,
                               "PhysicalSizeYUnit": "µm"})


def test_non_square_pixels_are_refused_with_both_sizes_and_the_action(tmp_path):
    _ome(tmp_path / "ns.ome.tiff", 0.25, 0.5)
    with pytest.raises(PixelSizeError, match=r"0\.25 um per pixel in x and 0\.5 um per pixel in y.*Resample"):
        Pyramid(tmp_path / "ns.ome.tiff").close()
    _ome(tmp_path / "sq.ome.tiff", 0.25, 0.2501)
    Pyramid(tmp_path / "sq.ome.tiff").close()


def test_a_missing_pixel_size_is_asked_for_by_name(tmp_path):
    tifffile.imwrite(tmp_path / "bare.tif", np.zeros((50, 60, 3), np.uint8), photometric="rgb")
    with pytest.raises(PixelSizeError, match=r"--um-per-px.*does not guess"):
        from tissuetie.pyramid import open_plain

        open_plain(tmp_path / "bare.tif")
    with pytest.raises(PixelSizeError, match="--um-per-px"):
        from tissuetie.pyramid import build_pyramid

        build_pyramid(tmp_path / "bare.tif", tmp_path / "out.ome.tiff")


def test_a_96_dpi_resolution_tag_is_a_default_and_not_a_pixel_size(tmp_path):
    tifffile.imwrite(tmp_path / "dpi.tif", np.zeros((50, 60, 3), np.uint8), photometric="rgb", resolution=(96, 96),
                     resolutionunit="INCH")
    with tifffile.TiffFile(tmp_path / "dpi.tif") as tif:
        assert pixel_sizes(tif) == {} and measured_um_per_px(tif) == (None, "none")
    tifffile.imwrite(tmp_path / "real.tif", np.zeros((50, 60, 3), np.uint8), photometric="rgb",
                     resolution=(1e4 / 0.25, 1e4 / 0.25), resolutionunit="CENTIMETER")
    with tifffile.TiffFile(tmp_path / "real.tif") as tif:
        assert pixel_sizes(tif)["tiff_resolution"] == pytest.approx(0.25)


def test_file_sources_that_disagree_over_one_percent_are_reported_with_both_values(tmp_path):
    from tissuetie.workflow import image_pixel_size

    tifffile.imwrite(tmp_path / "x.ome.tiff", np.zeros((50, 60, 3), np.uint8), photometric="rgb", ome=True,
                     resolution=(1e4 / 0.5, 1e4 / 0.5), resolutionunit="CENTIMETER",
                     metadata={"axes": "YXS", "PhysicalSizeX": 0.25, "PhysicalSizeXUnit": "µm", "PhysicalSizeY": 0.25,
                               "PhysicalSizeYUnit": "µm"})
    um, how, notes = image_pixel_size(tmp_path / "x.ome.tiff", None)
    assert um == 0.25 and how == "ome"
    assert len(notes) == 1 and "ome gives 0.25" in notes[0] and "tiff_resolution gives 0.5" in notes[0]
    um, how, notes = image_pixel_size(tmp_path / "x.ome.tiff", 0.3)
    assert how == "declared" and len(notes) == 3


def _doc(tier, residual, reasons=(), unit="cell", matrix=None):
    return {"section": "", "layer": "layer", "unit": unit, "tier": tier, "residual_um": residual, "fitted_um": None,
            "matrix": matrix or [[1, 0, 0], [0, 1, 0]], "proposer": "image_features", "source": "proposed",
            "status": "needs_review" if tier == "pending" else "verified", "reasons": [{"code": c, "text": c} for c in reasons],
            "measurement_kind": "nuclei", "limits": {"nucleus_um": 3, "tissue_um": 28, "region_um": 100},
            "measured_at": "x", "tissuetie_version": "0"}


def _project(tmp_path, docs: dict):
    root = tmp_path / "proj"
    pairs = []
    for name, doc in docs.items():
        folder = root / "sections" / name / "layer"
        folder.mkdir(parents=True)
        (folder / "transform.json").write_text(json.dumps({**doc, "section": name}))
        (folder / "measurement.json").write_text(json.dumps({"wall_s": 1.5, "peak_rss_mb": 300.0, "notes": [
            sup.PIXEL_NOTE + "a gives 1 but b gives 2."]}))
        pairs.append({"section": name, "layer": "layer", "platform": "xenium", "unit": doc["unit"], "n_points": 5,
                      "he_um_per_px": 0.25, "reference_um_per_px": 0.2125, "molecular": str(tmp_path / "cells.csv")})
    (root / "project.json").write_text(json.dumps({"name": "p", "pairs": pairs, "created_at": "x"}))
    return root


def test_a_pending_section_is_never_exported_as_a_transform_or_matrix(tmp_path):
    root = _project(tmp_path, {"good": _doc("tissue_verified", 12.0), "bad": _doc("pending", 400.0),
                               "blind": _doc("pending", None, ["not_measured"])})
    with pytest.raises(project.ExportRefused, match=r"bad/layer: not exported.*400\.0 um.*100 um region limit.*review app"):
        project.export(root, "transforms", tmp_path / "o1", sections=["bad"])
    with pytest.raises(project.ExportRefused, match="blind/layer: not exported.*was not measured"):
        project.export(root, "explorer_csv", tmp_path / "o2", sections=["blind"])
    written = project.export(root, "transforms", tmp_path / "o3", log=lambda m: None)
    names = {w.name for w in written}
    assert names == {"good_layer.json", "NOT_EXPORTED.txt"}
    listed = (tmp_path / "o3" / "NOT_EXPORTED.txt").read_text()
    assert "bad/layer" in listed and "blind/layer" in listed
    only_bad = _project(tmp_path / "x", {"bad": _doc("pending", 400.0)})
    with pytest.raises(project.ExportRefused, match="every section is pending"):
        project.export(only_bad, "transforms", tmp_path / "o4", log=lambda m: None)
    assert project.export(root, "summary", tmp_path / "o5")[0].is_file()


def test_a_region_level_section_carries_its_tier_in_the_name_and_inside(tmp_path):
    root = _project(tmp_path, {"near": _doc("region_level", 60.0)})
    written = project.export(root, "transforms", tmp_path / "o")
    assert [w.name for w in written] == ["near_layer__region_only.json"]
    doc = json.loads(written[0].read_text())
    assert doc["tier"] == "region_level" and doc["measured_tier"] == "region_level" and doc["tier_label"] == "region only"
    csv = project.export(root, "explorer_csv", tmp_path / "o2")
    assert [w.name for w in csv] == ["near_imagealignment__region_only.csv"]


def test_a_pending_residual_never_makes_a_section_region_level():
    limits = {"nucleus_um": 3, "tissue_um": 28, "region_um": 100}
    assert project.effective_tier(_doc("pending", 60.0), limits) == "pending"
    assert project.effective_tier(_doc("pending", 2.0), limits) == "pending"
    assert project.effective_tier(_doc("pending", 2.0, ["footprint_conflict"]), limits) == "pending"
    assert project.effective_tier(_doc("pending", 2.0, ["scale_conflict"]), limits) == "pending"
    assert project.effective_tier(_doc("pending", 2.0, ["pending"]), limits) == "pending"
    assert project.effective_tier(_doc("pending", 60.0, ["not_measured"]), limits) == "pending"
    assert project.effective_tier(_doc("pending", None), limits) == "pending"
    assert project.effective_tier(_doc("pending", 160.0), limits) == "pending"
    assert project.effective_tier(_doc("region_level", 60.0), limits) == "region_level"
    assert project.effective_tier({"residual_um": 2.0}, limits) == "pending"


def test_a_footprint_conflict_with_a_small_error_is_refused_with_its_reason_and_the_code_survives_export(tmp_path):
    root = _project(tmp_path, {"clash": _doc("pending", 2.0, ["pending", "footprint_conflict"]), "good": _doc("tissue_verified", 12.0)})
    with pytest.raises(project.ExportRefused, match=r"clash/layer: not exported.*footprint"):
        project.export(root, "transforms", tmp_path / "o1", sections=["clash"])
    written = project.export(root, "transforms", tmp_path / "o2", log=lambda m: None)
    assert {w.name for w in written} == {"good_layer.json", "NOT_EXPORTED.txt"}
    assert "clash/layer" in (tmp_path / "o2" / "NOT_EXPORTED.txt").read_text()
    table = project.summary_table(root, json.loads((root / "project.json").read_text())).set_index("section")
    assert table.loc["clash", "tier"] == "pending" and "footprint_conflict" in table.loc["clash", "reasons"]
    assert project.read_record(root, "clash")["tier"] == "pending"


def test_a_decision_is_stored_beside_the_tier_and_never_replaces_it(tmp_path):
    root = _project(tmp_path, {"bad": _doc("pending", 400.0), "good": _doc("tissue_verified", 12.0)})
    (root / "sections" / "bad" / "layer" / "decision.json").write_text(json.dumps({"decision": "accepted", "by": "me"}))
    (root / "sections" / "good" / "layer" / "decision.json").write_text(json.dumps({"decision": "flagged", "by": "me"}))
    with pytest.raises(project.ExportRefused, match="an acceptance does not change the measured tier"):
        project.export(root, "transforms", tmp_path / "o", sections=["bad"])
    doc = json.loads(project.export(root, "transforms", tmp_path / "o2", sections=["good"])[0].read_text())
    assert doc["tier"] == "tissue_verified" and doc["review_status"] == "flagged"
    table = project.summary_table(root, json.loads((root / "project.json").read_text()))
    row = table.set_index("section")
    assert row.loc["bad", "tier"] == "pending" and row.loc["bad", "review_status"] == "accepted"
    assert row.loc["good", "wall_s"] == 1.5 and row.loc["good", "peak_rss_mb"] == 300.0
    assert row.loc["good", "pixel_size_notes"] == "a gives 1 but b gives 2."


def _xenium_project(tmp_path, tier="tissue_verified", residual=12.0, name="breast_rep1 (Xenium-1.0.1)"):
    m, he_um = REAL_EXPLORER[name]
    rec = _record(m, he_um)
    doc = _doc(tier, residual, matrix=np.asarray(rec["matrix"])[:2].tolist())
    root = _project(tmp_path, {"S1": doc})
    project_file = json.loads((root / "project.json").read_text())
    project_file["pairs"][0]["he_um_per_px"] = he_um
    (root / "project.json").write_text(json.dumps(project_file))
    return root, m, he_um


def test_apply_to_real_xenium_cells_gives_the_vendor_reading_in_pixels(tmp_path):
    root, m, he_um = _xenium_project(tmp_path)
    table = tmp_path / "cells.csv"
    BREAST_REP1_CELLS.to_csv(table, index=False)
    out, sidecar = apply_table(root, table, section="S1", log=lambda m: None)
    got = pd.read_csv(out)
    xen_px = BREAST_REP1_CELLS[["x_centroid", "y_centroid"]].to_numpy() / XENIUM_PX
    vendor = (np.linalg.inv(np.asarray(m)) @ np.c_[xen_px, np.ones(6)].T).T[:, :2]
    assert np.allclose(got[["tissue_x_px", "tissue_y_px"]].to_numpy(), vendor, atol=1e-6)
    assert np.allclose(got[["tissue_x_um", "tissue_y_um"]].to_numpy(), vendor * he_um, atol=1e-6)
    side = json.loads(sidecar.read_text())
    assert side["input"]["detected_as"] == "Xenium cell table" and side["input"]["unit"] == "um"
    assert side["output"]["y_axis"] == "down" and "top left" in side["output"]["frame"] and side["tier"] == "tissue_verified"
    assert list(got.columns[:3]) == ["cell_id", "x_centroid", "y_centroid"]


def test_apply_forward_then_inverse_returns_the_input_within_a_millionth_of_a_micrometre(tmp_path):
    root, m, he_um = _xenium_project(tmp_path)
    table = tmp_path / "cells.csv"
    BREAST_REP1_CELLS.to_csv(table, index=False)
    fwd, _ = apply_table(root, table, section="S1", log=lambda m: None)
    back, side = apply_table(root, fwd, tmp_path / "back.csv", section="S1", inverse=True, x="tissue_x_um", y="tissue_y_um",
                             log=lambda m: None)
    got = pd.read_csv(back)
    assert np.abs(got[["layer_x_um", "layer_y_um"]].to_numpy() - BREAST_REP1_CELLS[["x_centroid", "y_centroid"]].to_numpy()).max() < 1e-6
    px, _ = apply_table(root, fwd, tmp_path / "back_px.csv", section="S1", inverse=True, x="tissue_x_px", y="tissue_y_px",
                        unit="px", log=lambda m: None)
    assert np.abs(pd.read_csv(px)[["layer_x_um", "layer_y_um"]].to_numpy() - BREAST_REP1_CELLS[["x_centroid", "y_centroid"]].to_numpy()).max() < 1e-6


def test_inverse_of_a_warp_returns_the_input():
    rng = np.random.default_rng(0)
    controls = rng.uniform(0, 1000, (30, 2))
    rec = {"base_matrix": [[1, 0.01, 5], [-0.01, 1, -4], [0, 0, 1]],
           "warp": {"kind": "thin_plate_spline", "controls": controls.tolist(), "shifts": rng.normal(0, 2, (30, 2)).tolist(),
                    "smoothing": 0.0}}
    xy = rng.uniform(100, 900, (50, 2))
    assert np.abs(inverse_points(rec, forward_points(rec, xy)) - xy).max() < 1e-6


def test_apply_refuses_a_pending_section_unless_the_flag_that_names_the_risk_is_given(tmp_path):
    root, *_ = _xenium_project(tmp_path, tier="pending", residual=400.0)
    table = tmp_path / "cells.csv"
    BREAST_REP1_CELLS.to_csv(table, index=False)
    with pytest.raises(ApplyError, match=rf"S1/layer: not applied.*400\.0 um.*pending.*{PENDING_FLAG}.*mis-pairing"):
        apply_table(root, table, section="S1", log=lambda m: None)
    out, sidecar = apply_table(root, table, section="S1", allow_pending=True, log=lambda m: None)
    assert json.loads(sidecar.read_text())["applied_pending"] is True
    assert main(["apply", str(root), str(table), "--section", "S1"]) == 2
    assert main(["apply", str(root), str(table), "--section", "S1", PENDING_FLAG, "--out", str(tmp_path / "o.csv")]) == 0


def test_apply_detects_columns_and_reads_tsv_and_parquet(tmp_path):
    root, *_ = _xenium_project(tmp_path)
    cases = {"x_location": ("x_location", "y_location"), "x": ("x", "y"), "x_um": ("x_um", "y_um")}
    for first, (cx, cy) in cases.items():
        frame = pd.DataFrame({cx: [100.0, 200.0], cy: [300.0, 400.0], "gene": ["a", "b"]})
        assert detect_columns(frame, None, None)[:2] == (cx, cy)
    sr = pd.DataFrame({"barcode": ["a"], "pxl_row_in_fullres": [5.0], "pxl_col_in_fullres": [6.0]})
    assert detect_columns(sr, None, None)[:3] == ("pxl_col_in_fullres", "pxl_row_in_fullres", "px")
    frame = pd.DataFrame({"x": [100.0, 200.0], "y": [300.0, 400.0]})
    frame.to_csv(tmp_path / "t.tsv", sep="\t", index=False)
    frame.to_parquet(tmp_path / "t.parquet")
    a, _ = apply_table(root, tmp_path / "t.tsv", section="S1", log=lambda m: None)
    b, _ = apply_table(root, tmp_path / "t.parquet", section="S1", log=lambda m: None)
    assert a.name.endswith(".tsv") and b.name.endswith(".parquet")
    assert np.allclose(pd.read_csv(a, sep="\t")[["tissue_x_um", "tissue_y_um"]], pd.read_parquet(b)[["tissue_x_um", "tissue_y_um"]])
    with pytest.raises(ApplyError, match=r"none of the known pairs.*--x and --y"):
        detect_columns(pd.DataFrame({"a": [1], "b": [2]}), None, None)
    with pytest.raises(ApplyError, match="Give --layer|no section nope"):
        apply_table(root, tmp_path / "t.tsv", section="nope", log=lambda m: None)


def test_the_package_has_no_stack_trace_for_a_failure_without_debug(tmp_path, capsys):
    assert main(["apply", str(tmp_path), str(tmp_path / "t.csv"), "--section", "S"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("tissuetie: ") and "Traceback" not in err and err.count("\n") == 1
    with pytest.raises(Exception):
        main(["--debug", "apply", str(tmp_path), str(tmp_path / "t.csv"), "--section", "S"])


ACTION = ("Give", "Run", "Use ", "Choose", "Name", "Check", "Correct", "Fix", "Convert", "Resample", "Export", "Align", "Remove",
          "Place", "Install", "Open", "Pass", "Drop", "Rerun", "Send")


def _action_named(message: str) -> bool:
    sentences = [x.strip() for x in message.split(". ") if x.strip()]
    return len(sentences) >= 2 and any(x.startswith(ACTION) for x in sentences[1:])


def _write(path: Path, text: str) -> Path:
    path.write_text(text)
    return path


def test_every_refusal_this_package_owns_names_a_next_action(tmp_path):
    from tissuetie import pyramid as pyr
    from tissuetie.config import ConfigError
    from tissuetie.workflow import check_pair

    one = pd.DataFrame({"x": [1.0, 2.0], "y": [1.0, 2.0]})
    one.to_csv(tmp_path / "t.csv", index=False)
    bad_loupe = _write(tmp_path / "loupe.json", json.dumps({"oligo": []}))
    cases = [
        (readers.ReaderError, lambda: readers.read_scalefactors(_write(tmp_path / "s1.json", "{"))),
        (readers.ReaderError, lambda: readers.read_scalefactors(_write(tmp_path / "s2.json", '{"a": 1}'))),
        (readers.ReaderError, lambda: readers.read_scalefactors(_write(tmp_path / "s3.json", '{"tissue_hires_scalef": 0}'))),
        (readers.ReaderError, lambda: readers.read_positions(tmp_path / "t.csv")),
        (readers.ReaderError, lambda: readers.read_loupe(bad_loupe)),
        (readers.ReaderError, lambda: readers.read_loupe(_write(tmp_path / "l2.json", "{"))),
        (readers.ReaderError, lambda: readers.read_explorer_matrix(_write(tmp_path / "e1.csv", "1,0\n0,1\n"))),
        (readers.ReaderError, lambda: readers.read_explorer_matrix(_write(tmp_path / "e2.csv", "1,0,0\n0,1,0\n0.1,0,1\n"))),
        (readers.ReaderError, lambda: readers.read_explorer_matrix(_write(tmp_path / "e3.csv", "0,0,0\n0,0,0\n0,0,1\n"))),
        (readers.ReaderError, lambda: readers.read_keypoints(tmp_path / "t.csv")),
        (readers.ReaderError, lambda: readers.read_image(tmp_path / "missing.png")),
        (readers.ReaderError, lambda: readers.lattice_um_per_px(_hd_positions(1, 2.0, 0.3))),
        (readers.ReaderError, lambda: readers.reference_um_per_px({"tissue_hires_scalef": 0.1}, None)),
        (readers.ReaderError, lambda: readers.read_experiment_xenium(_write(tmp_path / "x.xenium", "{}"))),
        (InputError, lambda: read_molecular(tmp_path / "nowhere")),
        (InputError, lambda: read_molecular(tmp_path)),
        (InputError, lambda: read_molecular(tmp_path / "t.csv", platform="merfish")),
        (InputError, lambda: read_molecular(_write(tmp_path / "bad.csv", "a,b\n1,2\n"))),
        (PixelSizeError, lambda: pyr.open_plain(_write_tif(tmp_path / "bare.tif"))),
        (PixelSizeError, lambda: Pyramid(_ome_path(tmp_path / "ns.ome.tiff"))),
        (ApplyError, lambda: detect_columns(pd.DataFrame({"a": [1]}), None, None)),
        (ApplyError, lambda: detect_columns(pd.DataFrame({"a": [1]}), "a", None)),
        (ApplyError, lambda: detect_columns(pd.DataFrame({"a": [1]}), "a", "q")),
        (project.ProjectError, lambda: project.read_project(tmp_path / "empty")),
        (project.ProjectError, lambda: project.export(_project(tmp_path / "p", {"g": _doc("tissue_verified", 5.0)}), "transforms", sections=["zz"])),
        (project.ProjectError, lambda: project.export(_project(tmp_path / "q", {"g": _doc("tissue_verified", 5.0)}), "nope")),
        (project.ExportRefused, lambda: project.export(_project(tmp_path / "r", {"g": _doc("pending", 500.0)}), "transforms", sections=["g"])),
        (InputError, lambda: check_pair("1,2", molecular=tmp_path / "t.csv", image=tmp_path / "none.tif")),
    ]
    for exc, call in cases:
        with pytest.raises(exc) as info:
            call()
        message = " ".join(str(info.value).split())
        assert "Traceback" not in message and "\n" not in str(info.value).strip(), message
        assert _action_named(message), message
    with pytest.raises(ConfigError):
        from tissuetie import config

        config.check("limits.tissue_um", -1)


def _write_tif(path: Path) -> Path:
    tifffile.imwrite(path, np.zeros((50, 60, 3), np.uint8), photometric="rgb")
    return path


def _ome_path(path: Path) -> Path:
    _ome(path, 0.25, 0.5)
    return path


def test_the_default_point_colour_is_visible_on_haematoxylin_and_no_unread_setting_is_offered():
    from tissuetie import config

    assert config.DEFAULTS["overlay.colour"] == "yellow"
    assert "display.decimals" not in config.BY_KEY and "display.decimals" not in config.DEFAULTS


def test_a_declared_pixel_size_beats_the_files_resolution_tag_in_the_pyramid_and_says_so(tmp_path):
    from tissuetie.pyramid import Pyramid, build_pyramid

    tifffile.imwrite(tmp_path / "x.tif", np.full((600, 700, 3), 180, np.uint8), photometric="rgb",
                     resolution=(1e4 / 0.25, 1e4 / 0.25), resolutionunit="CENTIMETER")
    info = build_pyramid(tmp_path / "x.tif", tmp_path / "x.ome.tiff", um_per_px_declared=0.3, work_dir=tmp_path / "w")
    assert info.um_per_px == 0.3 and info.um_per_px_source == "declared" and info.um_per_px_measured == pytest.approx(0.25)
    assert any("0.2500" in w and "0.3000" in w and "was used" in w for w in info.warnings)
    with tifffile.TiffFile(tmp_path / "x.ome.tiff") as tif:
        from tissuetie.pyramid import measured_um_per_px

        assert measured_um_per_px(tif)[0] == pytest.approx(0.3)
    kept = build_pyramid(tmp_path / "x.tif", tmp_path / "y.ome.tiff", work_dir=tmp_path / "w")
    assert kept.um_per_px == pytest.approx(0.25) and kept.um_per_px_source == "tiff_resolution"
