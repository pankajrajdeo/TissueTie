import json

import numpy as np
import pandas as pd
import pytest
from PIL import Image

from tissuetie.propose import readers
from tissuetie.propose import supplied as sup

UM_FULL = 0.5
HIRES_SCALEF = 0.08
POSITION_COLUMNS = ["barcode", "in_tissue", "array_row", "array_col", "pxl_row_in_fullres", "pxl_col_in_fullres"]


def _lattice(rows: int = 12, cols: int = 24) -> pd.DataFrame:
    out = []
    for r in range(rows):
        for c in range(r % 2, cols, 2):
            out.append((f"AAAC{r:02d}{c:02d}-1", 1, r, c, 1000 + r * 100 * np.sqrt(3) / 2 / UM_FULL,
                        2000 + c * 50 / UM_FULL))
    return pd.DataFrame(out, columns=POSITION_COLUMNS)


@pytest.fixture
def space_ranger(tmp_path):
    spatial = tmp_path / "spatial"
    spatial.mkdir()
    (spatial / "scalefactors_json.json").write_text(json.dumps({
        "spot_diameter_fullres": 89.4, "tissue_hires_scalef": HIRES_SCALEF, "fiducial_diameter_fullres": 144.4,
        "tissue_lowres_scalef": 0.024}))
    frame = _lattice()
    frame.to_csv(spatial / "tissue_positions.csv", index=False)
    frame.to_csv(spatial / "tissue_positions_list.csv", index=False, header=False)
    frame.to_parquet(spatial / "tissue_positions.parquet")
    Image.fromarray((np.random.default_rng(0).random((60, 80, 3)) * 255).astype(np.uint8)).save(
        spatial / "tissue_hires_image.png")
    return spatial


def test_scalefactors_are_read_and_a_foreign_json_is_refused(space_ranger, tmp_path):
    f = readers.read_scalefactors(space_ranger / "scalefactors_json.json")
    assert f["tissue_hires_scalef"] == HIRES_SCALEF and f["spot_diameter_fullres"] == 89.4
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"a": 1}))
    with pytest.raises(readers.ReaderError, match="not a Space Ranger scale factors file"):
        readers.read_scalefactors(other)
    other.write_text(json.dumps({"tissue_hires_scalef": 0}))
    with pytest.raises(readers.ReaderError, match="not positive"):
        readers.read_scalefactors(other)
    other.write_text("{")
    with pytest.raises(readers.ReaderError, match="not readable JSON"):
        readers.read_scalefactors(other)


@pytest.mark.parametrize("name", ["tissue_positions.csv", "tissue_positions_list.csv", "tissue_positions.parquet"])
def test_positions_are_read_from_the_header_headerless_and_parquet_forms(space_ranger, name):
    got = readers.read_positions(space_ranger / name)
    assert list(got.columns) == POSITION_COLUMNS and len(got) == len(_lattice())
    assert got["barcode"].iloc[0] == "AAAC0000-1"
    assert np.allclose(got["pxl_col_in_fullres"].to_numpy(float), _lattice()["pxl_col_in_fullres"].to_numpy(float))


def test_positions_without_the_needed_columns_are_refused(tmp_path):
    path = tmp_path / "tissue_positions.csv"
    pd.DataFrame({"barcode": ["a"], "in_tissue": [1]}).to_csv(path, index=False)
    with pytest.raises(readers.ReaderError, match="lack"):
        readers.read_positions(path)


def test_pixel_size_comes_from_the_spot_lattice_and_the_scale_factor(space_ranger):
    positions = readers.read_positions(space_ranger / "tissue_positions.csv")
    assert readers.lattice_um_per_px(positions) == pytest.approx(UM_FULL, rel=1e-6)
    factors = readers.read_scalefactors(space_ranger / "scalefactors_json.json")
    um, how = readers.reference_um_per_px(factors, positions)
    assert um == pytest.approx(UM_FULL / HIRES_SCALEF, rel=1e-6) and how == "spot lattice"
    um, how = readers.reference_um_per_px({**factors, "microns_per_pixel": 0.4}, None)
    assert um == pytest.approx(0.4 / HIRES_SCALEF) and how == "microns_per_pixel"
    with pytest.raises(readers.ReaderError, match="positions"):
        readers.reference_um_per_px(factors, None)


def test_loupe_alignment_is_read_and_checked(tmp_path):
    doc = {"serialNumber": "V10", "area": "A1", "transform": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
           "oligo": [{"row": 0, "col": 0, "imageX": 10.5, "imageY": 20.5, "dia": 90},
                     {"row": 0, "col": 2, "imageX": 210.5, "imageY": 20.5, "dia": 90}],
           "fiducial": [{"imageX": 5.0, "imageY": 6.0, "dia": 140}]}
    path = tmp_path / "loupe.json"
    path.write_text(json.dumps(doc))
    got = readers.read_loupe(path)
    assert len(got.oligo) == 2 and got.serial == "V10" and len(got.fiducials) == 1
    path.write_text(json.dumps({**doc, "transform": [[1, 0], [0, 1]]}))
    with pytest.raises(readers.ReaderError, match="3x3"):
        readers.read_loupe(path)
    path.write_text(json.dumps({"oligo": []}))
    with pytest.raises(readers.ReaderError, match="Loupe alignment"):
        readers.read_loupe(path)


def test_explorer_matrix_round_trips_and_a_perspective_or_singular_matrix_is_refused(tmp_path):
    m = np.array([[1.1, 0.2, 30.0], [-0.2, 1.1, -12.0], [0, 0, 1.0]])
    path = tmp_path / "x_imagealignment.csv"
    readers.write_explorer_matrix(path, m)
    assert np.allclose(readers.read_explorer_matrix(path), m)
    path.write_text("1,0,0\n0,1,0\n0.001,0,1\n")
    with pytest.raises(readers.ReaderError, match="perspective"):
        readers.read_explorer_matrix(path)
    path.write_text("0,0,0\n0,0,0\n0,0,1\n")
    with pytest.raises(readers.ReaderError, match="singular"):
        readers.read_explorer_matrix(path)
    path.write_text("1,0\n0,1\n")
    with pytest.raises(readers.ReaderError, match="3x3"):
        readers.read_explorer_matrix(path)


@pytest.mark.parametrize("names", [("fixedX", "fixedY", "alignmentX", "alignmentY"),
                                   ("fixedX", "fixedY", "movingX", "movingY")])
def test_explorer_keypoints_are_read_under_either_naming(tmp_path, names):
    rows = np.array([[10.0, 20.0, 110.0, 220.0], [30.0, 5.0, 130.0, 205.0], [8.0, 90.0, 108.0, 290.0]])
    path = tmp_path / "kp.csv"
    pd.DataFrame(rows, columns=names).to_csv(path, index=False)
    assert np.allclose(readers.read_keypoints(path), rows)
    pd.DataFrame(rows[:2], columns=names).to_csv(path, index=False)
    with pytest.raises(readers.ReaderError, match="at least 3"):
        readers.read_keypoints(path)
    pd.DataFrame(rows, columns=["a", "b", "c", "d"]).to_csv(path, index=False)
    with pytest.raises(readers.ReaderError, match="columns"):
        readers.read_keypoints(path)


def test_images_are_read_as_uint8_and_reduced_to_a_bounded_side(tmp_path):
    arr = (np.random.default_rng(1).random((300, 500, 3)) * 255).astype(np.uint8)
    Image.fromarray(arr).save(tmp_path / "a.png")
    img, reduction = readers.read_image(tmp_path / "a.png")
    assert img.dtype == np.uint8 and img.shape == (300, 500, 3) and reduction == 1.0
    small, reduction = readers.read_image(tmp_path / "a.png", max_side=250)
    assert max(small.shape[:2]) <= 250 and reduction == 2.0
    import tifffile

    tifffile.imwrite(tmp_path / "g.tif", (np.random.default_rng(2).random((200, 300)) * 60000).astype(np.uint16))
    grey, reduction = readers.read_image(tmp_path / "g.tif")
    assert grey.dtype == np.uint8 and grey.shape == (200, 300) and grey.max() == 255
    with pytest.raises(readers.ReaderError, match="cannot be read"):
        readers.read_image(tmp_path / "missing.png")














def test_the_explorer_matrix_is_read_as_he_pixels_to_xenium_pixels_and_composed_through_the_pixel_sizes():
    m = np.array([[1.0, 0.0, 40.0], [0.0, 1.0, -20.0], [0.0, 0.0, 1.0]])
    cand = sup.explorer_candidates(m, fixed_um_per_px=0.2125, he_um_per_px=0.5)[0]
    p_um = np.array([[85.0, 42.5]])
    fixed_px = p_um / 0.2125
    mapped = (np.asarray(cand.transform["matrix"])[:2, :2] @ p_um.T).T + np.asarray(cand.transform["matrix"])[:2, 2]
    assert np.allclose(mapped, (fixed_px - [40.0, -20.0]) * 0.5)
    assert cand.name == "explorer.alignment_file"


def test_supplied_inputs_read_the_reference_the_keypoints_and_the_loupe_placements(space_ranger, tmp_path):
    spatial = space_ranger
    pd.DataFrame([[10.0, 20.0, 100.0, 200.0]] * 3 + [[30.0, 5.0, 130.0, 205.0]] * 3,
                 columns=["fixedX", "fixedY", "alignmentX", "alignmentY"]).to_csv(tmp_path / "kp.csv", index=False)
    positions = readers.read_positions(spatial / "tissue_positions.csv")
    first = positions.iloc[0]
    (tmp_path / "loupe.json").write_text(json.dumps({
        "transform": np.eye(3).tolist(),
        "oligo": [{"row": int(first.array_row), "col": int(first.array_col), "imageX": 400.0, "imageY": 300.0, "dia": 90},
                  {"row": int(positions.iloc[1].array_row), "col": int(positions.iloc[1].array_col), "imageX": 410.0,
                   "imageY": 330.0, "dia": 90},
                  {"row": int(positions.iloc[2].array_row), "col": int(positions.iloc[2].array_col), "imageX": 450.0,
                   "imageY": 310.0, "dia": 90}]}))
    files = sup.Files(reference_image=spatial / "tissue_hires_image.png", scalefactors=spatial / "scalefactors_json.json",
                      positions=spatial / "tissue_positions.csv", keypoints=tmp_path / "kp.csv",
                      loupe=tmp_path / "loupe.json", explorer_alignment=tmp_path / "missing.csv",
                      reference_um_per_px=0.2125)
    got = sup.load(files, he_um_per_px=0.5)
    assert got.reference is not None and got.reference.um_per_px == pytest.approx(0.2125)
    assert got.reference_info["pixel_size_from"] == "declared"
    kp, lp = got.correspondences
    assert kp.name == "keypoints" and np.allclose(kp.layer_um[0], [10 * 0.2125, 20 * 0.2125])
    assert np.allclose(kp.image_um[0], [100 * 0.5, 200 * 0.5])
    assert lp.name == "loupe" and len(lp.layer_um) == 3
    assert np.allclose(lp.layer_um[0], [first.pxl_col_in_fullres * UM_FULL, first.pxl_row_in_fullres * UM_FULL])
    assert np.allclose(lp.image_um[0], [400 * 0.5, 300 * 0.5])
    assert any("missing.csv" in n for n in got.notes)


def test_a_reference_without_a_declared_pixel_size_takes_it_from_the_scale_factors_and_lattice(space_ranger):
    files = sup.Files(reference_image=space_ranger / "tissue_hires_image.png",
                      scalefactors=space_ranger / "scalefactors_json.json",
                      positions=space_ranger / "tissue_positions_list.csv")
    got = sup.load(files, he_um_per_px=0.5)
    assert got.reference_info["pixel_size_from"] == "spot lattice"
    assert got.reference.um_per_px == pytest.approx(UM_FULL / HIRES_SCALEF)
    bare = sup.load(sup.Files(reference_image=space_ranger / "tissue_hires_image.png"), he_um_per_px=0.5)
    assert bare.reference is not None and bare.reference.size_estimated and bare.fixed_um_per_px is None
    assert bare.reference_info["pixel_size_from"] == "estimated from the match to the H&E"
    assert any("pixel size" in n and "estimated" in n for n in bare.notes)


class _Node(dict):
    def __init__(self, items=None, attrs=None):
        super().__init__(items or {})
        self.attrs = attrs or {}

    def group_keys(self):
        return iter(self)


def _spatialdata_root(scale, axes, points):
    element = _Node(attrs={"coordinateTransformations": [{"type": "scale", "scale": scale, "output": {"name": "global"}}],
                           "axes": [{"name": a} for a in axes]})
    table = _Node({"obsm": {"spatial": np.asarray(points, float)}}, {"spatialdata_attrs": {"region": "cells"}})
    return _Node({"tables": _Node({"cells": table}), "shapes": _Node({"cells": element})})


@pytest.mark.parametrize("scale,axes", [([3.0, 2.0], ["x", "y"]), ([2.0, 3.0], ["y", "x"]), ([1.0, 2.0, 3.0], ["c", "y", "x"])])
def test_an_anisotropic_element_scale_multiplies_each_axis_by_its_own_factor(monkeypatch, tmp_path, scale, axes):
    monkeypatch.setattr(readers, "_zarr_root", lambda path: _spatialdata_root(scale, axes, [[10.0, 10.0], [1.0, 4.0], [0.0, 1.0]]))
    got = readers.read_spatialdata(tmp_path / "x.zarr")
    assert np.allclose(got.xy, [[30.0, 20.0], [3.0, 8.0], [0.0, 2.0]])
    assert any("3 in x and 2 in y" in n for n in got.notes)


@pytest.mark.parametrize("shape,max_side,step", [((1000, 1000), 340, 3), ((1001, 1003), 500, 3), ((600, 1200), 400, 3)])
def test_a_reduced_image_keeps_its_origin_and_the_whole_factor_on_both_axes(shape, max_side, step):
    xs, ys = np.meshgrid(np.arange(shape[1], dtype=np.float32), np.arange(shape[0], dtype=np.float32))
    small = [readers.downsample(a, max_side) for a in (xs, ys)]
    assert all(s == step for _, s in small) and small[0][0].shape == (shape[0] // step, shape[1] // step)
    cx, cy = small[0][0][0], small[1][0][:, 0]
    assert np.allclose(cx + 0.5, (np.arange(len(cx)) + 0.5) * step) and np.allclose(cy + 0.5, (np.arange(len(cy)) + 0.5) * step)


def test_five_pixels_reduced_to_two_are_two_pixels_wide_each_not_five_thirds():
    row = np.arange(5, dtype=np.uint8) * 10
    small, step = readers.downsample(np.tile(row, (2, 1)), 3)
    assert step == 2 and small.shape == (1, 2) and small[0].tolist() == [5, 25]
