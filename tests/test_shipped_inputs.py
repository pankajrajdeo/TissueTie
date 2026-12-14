import zipfile
from pathlib import Path

import numpy as np
import pytest
import zarr
from PIL import Image

from test_input_output import _action_named
from tissuetie.cli import main
from tissuetie.inputs import read_molecular
from tissuetie.propose import readers

h5py = pytest.importorskip("h5py")

XY = np.c_[np.arange(40.0), np.arange(40.0) * 2 + 5]


def _h5ad(path: Path, obsm: dict, uns: bool = False) -> Path:
    with h5py.File(path, "w") as f:
        f.create_group("obs")
        f.create_dataset("X", data=np.zeros((len(XY), 3)))
        group = f.create_group("obsm")
        for key, value in obsm.items():
            group.create_dataset(key, data=value)
        if uns:
            f.create_group("uns").create_group("spatial")
    return path


def _sdata(root: Path, tables: dict, zarr_format: int = 2) -> Path:
    top = zarr.open_group(str(root), mode="w", zarr_format=zarr_format)
    group = top.create_group("tables")
    for name, xy in tables.items():
        group.create_group(name).create_group("obsm").create_array("spatial", data=xy)
    return root


def _zip(folder: Path, dest: Path, prefix: str = "") -> Path:
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(folder.rglob("*")):
            if p.is_file():
                z.write(p, prefix + str(p.relative_to(folder)))
    return dest


def test_an_h5ad_with_spatial_coordinates_is_read_from_obsm(tmp_path):
    path = _h5ad(tmp_path / "GSM9336946_ARDS_LUL.h5ad", {"spatial": XY, "X_pca": np.zeros((40, 2))})
    mol = read_molecular(path)
    assert np.allclose(mol.xy, XY) and mol.platform == "cell_table" and mol.unit == "cells"
    assert "AnnData" in mol.notes[0] and mol.unit_unstated


def test_an_h5ad_without_spatial_coordinates_is_refused_in_a_sentence_that_names_what_to_give(tmp_path):
    path = _h5ad(tmp_path / "GSM9336946_ARDS_LUL.h5ad", {"X_pca": np.zeros((40, 2))})
    with pytest.raises(readers.ReaderError) as info:
        read_molecular(path)
    message = " ".join(str(info.value).split())
    assert "AnnData" in message and "no spatial coordinates" in message and "X_pca" in message
    assert "codec" not in message and "utf-8" not in message
    assert _action_named(message) and "\n" not in str(info.value)


def test_an_hdf5_file_that_is_not_anndata_is_refused_by_name(tmp_path):
    path = tmp_path / "matrix.h5"
    with h5py.File(path, "w") as f:
        f.create_dataset("counts", data=np.zeros(3))
    with pytest.raises(readers.ReaderError, match="not an AnnData object") as info:
        read_molecular(path)
    assert _action_named(" ".join(str(info.value).split()))


@pytest.mark.parametrize("zarr_format", [2, 3])
@pytest.mark.parametrize("prefix", ["", "sdata_lung_s1.zarr/"])
def test_a_spatialdata_zip_gives_the_cells_table_centroids_and_says_which_table_and_unit(tmp_path, zarr_format, prefix):
    folder = _sdata(tmp_path / "sdata_lung_s1.zarr", {"table_cells": XY, "table_nuclei": XY + 1.0}, zarr_format)
    mol = read_molecular(_zip(folder, tmp_path / "sdata_lung_s1.zarr.zip", prefix))
    assert np.allclose(mol.xy, XY)
    assert "table_cells" in mol.notes[0] and "whose name says cells" in mol.notes[0] and mol.unit_unstated
    assert np.allclose(read_molecular(folder).xy, XY)


def test_a_spatialdata_container_with_ambiguous_tables_is_asked_for_by_name_and_answered_by_table(tmp_path):
    folder = _sdata(tmp_path / "s.zarr", {"first": XY, "second": XY + 1.0})
    with pytest.raises(readers.ReaderError, match="several tables") as info:
        read_molecular(folder)
    assert "first, second" in str(info.value) and _action_named(" ".join(str(info.value).split()))
    assert np.allclose(read_molecular(folder, table_name="second").xy, XY + 1.0)
    with pytest.raises(readers.ReaderError, match="no table named"):
        read_molecular(folder, table_name="third")


def test_an_unreadable_spatialdata_container_is_one_sentence_and_never_lists_its_members(tmp_path):
    bad = tmp_path / "broken.zarr.zip"
    with zipfile.ZipFile(bad, "w") as z:
        for i in range(30):
            z.writestr(f"images/member_number_{i}/0/0", b"x")
    with pytest.raises(readers.ReaderError) as info:
        read_molecular(bad)
    message = " ".join(str(info.value).split())
    assert "member_number" not in message and _action_named(message) and "\n" not in str(info.value)
    notzip = tmp_path / "plain.zarr"
    notzip.mkdir()
    (notzip / "zarr.json").write_text("{")
    with pytest.raises(readers.ReaderError) as info:
        read_molecular(notzip)
    assert _action_named(" ".join(str(info.value).split())) and "\n" not in str(info.value)


def test_the_command_line_reads_an_h5ad_and_refuses_one_without_coordinates_in_one_line(tmp_path, capsys):
    bare = _h5ad(tmp_path / "GSM9336946_ARDS_LUL.h5ad", {})
    image = tmp_path / "he.png"
    Image.fromarray(np.full((20, 20, 3), 230, np.uint8)).save(image)
    assert main(["align", str(bare), "--image", str(image), "--um-per-px", "1", "--out", str(tmp_path / "p")]) == 2
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "AnnData" in err and "utf-8" not in err


from test_space_ranger_layouts import COLUMNS, lattice  # noqa: E402

GEO = "slide1_2um_"


def _geo_folder(root: Path, prefix: str = GEO, other: bool = False) -> Path:
    import json
    import pandas as pd

    root.mkdir(parents=True, exist_ok=True)
    lattice(n_rows=12, n_cols=24, um_per_px=0.5, hd=True, bin_um=2.0).to_parquet(root / "plain.parquet", index=False)
    import gzip

    with gzip.open(root / f"{prefix}tissue_positions.parquet.gz", "wb") as out:
        out.write((root / "plain.parquet").read_bytes())
    (root / "plain.parquet").unlink()
    (root / f"{prefix}scalefactors_json.json").write_text(json.dumps({"bin_size_um": 2.0, "tissue_hires_scalef": 0.1}))
    if other:
        (root / "slide1_8um_scalefactors_json.json").write_text(json.dumps({"bin_size_um": 8.0, "tissue_hires_scalef": 0.1}))
    return root


def test_visium_hd_files_as_geo_ships_them_are_read_with_the_scalefactors_found_beside_the_positions(tmp_path):
    folder = _geo_folder(tmp_path, other=True)
    mol = read_molecular(folder / f"{GEO}tissue_positions.parquet.gz")
    assert mol.platform == "visium_hd" and mol.unit == "bins" and len(mol.xy) == 12 * 24
    assert mol.layer_um_per_px == pytest.approx(0.5, rel=1e-6)
    assert mol.files.scalefactors.name == "slide1_2um_scalefactors_json.json"
    assert any("slide1_2um_scalefactors_json.json" in n for n in mol.notes)
    assert read_molecular(folder).platform == "visium_hd"


def test_scalefactors_can_be_named_and_a_bin_table_without_them_says_which_option_gives_them(tmp_path):
    folder = _geo_folder(tmp_path / "geo")
    named = folder / "elsewhere.json"
    (folder / "slide1_2um_scalefactors_json.json").rename(named)
    with pytest.raises(readers.ReaderError, match="--scalefactors") as info:
        read_molecular(folder / f"{GEO}tissue_positions.parquet.gz")
    assert _action_named(" ".join(str(info.value).split()))
    mol = read_molecular(folder / f"{GEO}tissue_positions.parquet.gz", scalefactors_file=named)
    assert mol.platform == "visium_hd" and mol.files.scalefactors == named
    from tissuetie.inputs import InputError

    with pytest.raises(InputError, match="--scalefactors"):
        read_molecular(folder / f"{GEO}tissue_positions.parquet.gz", scalefactors_file=folder / "nowhere.json")


def test_two_scalefactors_files_for_other_prefixes_are_not_guessed_between(tmp_path):
    folder = _geo_folder(tmp_path, prefix="a_")
    (folder / "a_scalefactors_json.json").rename(folder / "b_scalefactors_json.json")
    (folder / "b_scalefactors_json.json").write_text((folder / "b_scalefactors_json.json").read_text())
    (folder / "c_scalefactors_json.json").write_text((folder / "b_scalefactors_json.json").read_text())
    with pytest.raises(readers.ReaderError, match="bin size is not known"):
        read_molecular(folder / "a_tissue_positions.parquet.gz")


def test_a_gzipped_csv_of_positions_is_read(tmp_path):
    import gzip

    frame = lattice()
    path = tmp_path / "slide1_tissue_positions.csv.gz"
    with gzip.open(path, "wt") as out:
        frame.to_csv(out, index=False)
    got = readers.read_positions(path)
    assert len(got) == len(frame) and "header row" in got.attrs["layout"]
    assert read_molecular(path).platform == "visium"


def test_the_headerless_space_ranger_list_is_detected_by_content_without_a_platform(tmp_path):
    frame = lattice()
    path = tmp_path / "positions_export.csv"
    frame.to_csv(path, header=False, index=False)
    mol = read_molecular(path)
    assert mol.platform == "visium" and len(mol.xy) == len(frame)
    assert any("without a header" in n for n in mol.notes)
    assert read_molecular(_named(tmp_path, "tissue_positions_list.csv", frame)).platform == "visium"


def _named(folder: Path, name: str, frame) -> Path:
    frame.to_csv(folder / name, header=False, index=False)
    return folder / name


def test_a_plain_numeric_table_with_six_columns_is_still_a_cell_table(tmp_path):
    import pandas as pd

    path = tmp_path / "cells.csv"
    pd.DataFrame({"x": np.arange(10.0), "y": np.arange(10.0), "a": 1, "b": 2, "c": 3, "d": 4}).to_csv(path, index=False)
    assert read_molecular(path).platform == "cell_table"


def test_an_image_smaller_than_the_capture_area_is_said_in_one_sentence_naming_the_crop_offset(tmp_path):
    from PIL import Image

    from tissuetie.inputs import crop_note

    mol = read_molecular(_named(tmp_path, "tissue_positions_list.csv", lattice(n_rows=30, n_cols=60, um_per_px=0.5)))
    note = crop_note(mol, (2000.0, 1500.0))
    assert "smaller than the capture area" in note and "crop offset" in note and note.count(". ") == 0
    assert crop_note(mol, (1e6, 1e6)) is None
    image = tmp_path / "crop.png"
    Image.fromarray(np.full((300, 400, 3), 235, np.uint8)).save(image)
    import io
    from contextlib import redirect_stderr

    err = io.StringIO()
    with redirect_stderr(err):
        main(["align", str(tmp_path / "tissue_positions_list.csv"), "--image", str(image), "--um-per-px", "5",
              "--out", str(tmp_path / "project")])
    assert "crop offset" in err.getvalue()


from tissuetie.propose import supplied as sup  # noqa: E402

XENIUM_UM = 0.2125
NATIVE_UM = 0.2523
SCALE = NATIVE_UM / XENIUM_UM


def _explorer_matrix(path: Path) -> np.ndarray:
    m = np.array([[SCALE, 0.0, 120.0], [0.0, SCALE, -35.0], [0.0, 0.0, 1.0]])
    readers.write_explorer_matrix(path, m)
    return m


def _xenium_folder(root: Path, with_experiment: bool = True) -> Path:
    import gzip
    import json

    import pandas as pd

    cells = root / "cell_feature_matrix_dir"
    cells.mkdir(parents=True)
    with gzip.open(cells / "cells.csv.gz", "wt") as out:
        pd.DataFrame({"cell_id": range(30), "x_centroid": np.arange(30.0), "y_centroid": np.arange(30.0) * 2}).to_csv(out, index=False)
    if with_experiment:
        (root / "experiment.xenium").write_text(json.dumps({"pixel_size": XENIUM_UM, "analysis_sw_version": "xenium-2.0.0.10"}))
    return cells


def test_the_xenium_pixel_size_comes_from_experiment_xenium_in_the_folder_or_its_parent_and_an_override_wins(tmp_path):
    cells = _xenium_folder(tmp_path)
    for given in (cells / "cells.csv.gz", cells):
        mol = read_molecular(given)
        assert mol.platform == "xenium" and mol.fixed_um_per_px == pytest.approx(XENIUM_UM) and mol.fixed_source == "experiment.xenium"
        assert mol.files.reference_um_per_px == pytest.approx(XENIUM_UM)
        assert any("read from" in n and "experiment.xenium" in n for n in mol.notes)
    over = read_molecular(cells / "cells.csv.gz", reference_um_per_px=0.25)
    assert over.fixed_um_per_px == 0.25 and over.fixed_source == "declared"
    assert read_molecular(_xenium_folder(tmp_path / "none", with_experiment=False)).fixed_um_per_px is None


def test_an_explorer_matrix_is_always_reported_with_what_it_implies(tmp_path):
    path = tmp_path / "matrix.csv"
    _explorer_matrix(path)
    agree = sup.load(sup.Files(explorer_alignment=path, reference_um_per_px=XENIUM_UM), he_um_per_px=NATIVE_UM)
    note = next(n for n in agree.notes if n.startswith(sup.EXPLORER_NOTE))
    assert "was read" in note and "0.2523 um per H&E pixel" in note and "a candidate like any other" in note
    assert not [n for n in agree.notes if n.startswith(sup.PIXEL_NOTE)]
    unused = sup.load(sup.Files(explorer_alignment=path), he_um_per_px=NATIVE_UM)
    note = next(n for n in unused.notes if n.startswith(sup.EXPLORER_NOTE))
    assert "not used" in note and "experiment.xenium" in note and "--reference-um-per-px" in note


def test_an_explorer_matrix_that_disagrees_with_the_image_pixel_size_offers_the_rescaled_placement_as_a_labelled_candidate(tmp_path):
    path = tmp_path / "matrix.csv"
    m = _explorer_matrix(path)
    declared = 0.5
    loaded = sup.load(sup.Files(explorer_alignment=path, reference_um_per_px=XENIUM_UM), he_um_per_px=declared)
    note = next(n for n in loaded.notes if n.startswith(sup.EXPLORER_NOTE))
    assert f"{NATIVE_UM / declared:.5g}" in note and "resampled copy" in note
    first, rescaled = sup.explorer_candidates(loaded.explorer, XENIUM_UM, declared)
    assert first.name == "explorer.alignment_file" and rescaled.name == "explorer.alignment_file_rescaled"
    assert "resampled copy" in rescaled.method and rescaled.evidence["rescale_ratio"] == pytest.approx(NATIVE_UM / declared)
    ratio = NATIVE_UM / declared
    a, b = np.asarray(first.transform["matrix"]), np.asarray(rescaled.transform["matrix"])
    assert np.allclose(b[:2], a[:2] * ratio)
    u = np.array([[1234.0, 567.0]])
    native_px = (np.linalg.inv(m) @ np.r_[u[0] / XENIUM_UM, 1.0])[:2]
    assert np.allclose(b[:2, :2] @ u[0] + b[:2, 2], native_px * NATIVE_UM)
    assert len(sup.explorer_candidates(loaded.explorer, XENIUM_UM, NATIVE_UM)) == 1


def test_the_command_says_it_read_the_explorer_matrix_and_finds_the_pixel_size_in_experiment_xenium(tmp_path):
    import io
    from contextlib import redirect_stderr

    from PIL import Image

    cells = _xenium_folder(tmp_path / "run")
    matrix = tmp_path / "he_imagealignment.csv"
    _explorer_matrix(matrix)
    image = tmp_path / "he.png"
    Image.fromarray(np.full((200, 300, 3), 235, np.uint8)).save(image)
    err = io.StringIO()
    with redirect_stderr(err):
        main(["align", str(cells), "--image", str(image), "--um-per-px", "0.5", "--alignment", str(matrix),
              "--out", str(tmp_path / "project")])
    text = err.getvalue()
    assert "Explorer alignment matrix: he_imagealignment.csv was read" in text and "resampled copy" in text


from tissuetie.inputs import InputError, check_coordinate_unit  # noqa: E402


def _scanpy_h5ad(path: Path, libraries: dict, frame=None, microns_per_pixel=None) -> Path:
    frame = lattice(n_rows=12, n_cols=24, um_per_px=0.5) if frame is None else frame
    n = len(frame)
    with h5py.File(path, "w") as f:
        obs = f.create_group("obs")
        obs.attrs["encoding-type"] = "dataframe"
        obs.create_dataset("_index", data=np.array(frame["barcode"], dtype="S"))
        for col in ("in_tissue", "array_row", "array_col"):
            obs.create_dataset(col, data=frame[col].to_numpy(np.int64))
        f.create_dataset("X", data=np.zeros((n, 2)))
        f.create_group("obsm").create_dataset("spatial", data=frame[["pxl_col_in_fullres", "pxl_row_in_fullres"]].to_numpy(float))
        spatial = f.create_group("uns").create_group("spatial")
        for name, scale in libraries.items():
            lib = spatial.create_group(name)
            lib.create_group("images").create_dataset("hires", data=np.zeros((8, 8, 3), np.uint8))
            sf = lib.create_group("scalefactors")
            for key, value in {"tissue_hires_scalef": 0.08, "spot_diameter_fullres": 89.4, **scale}.items():
                sf.create_dataset(key, data=value)
            if microns_per_pixel:
                sf.create_dataset("microns_per_pixel", data=microns_per_pixel)
    return path


def test_a_scanpy_visium_h5ad_is_read_as_full_resolution_pixels_through_the_scale_factors(tmp_path):
    frame = lattice(n_rows=12, n_cols=24, um_per_px=0.5)
    mol = read_molecular(_scanpy_h5ad(tmp_path / "GSM9336946.h5ad", {"V10T03-279-B1": {}}, frame))
    assert mol.platform == "visium" and mol.unit == "spots" and not mol.unit_unstated
    assert mol.layer_um_per_px == pytest.approx(0.5, rel=1e-6)
    assert np.allclose(mol.xy, frame[["pxl_col_in_fullres", "pxl_row_in_fullres"]].to_numpy(float) * 0.5)
    assert any("full-resolution pixels" in n and "V10T03-279-B1" in n for n in mol.notes)
    assert any(n.startswith("Coordinate unit: pixels of 0.5") for n in mol.notes)


def test_a_scanpy_visium_hd_h5ad_with_a_bin_size_is_a_bin_table_and_microns_per_pixel_is_preferred(tmp_path):
    hd = lattice(n_rows=12, n_cols=24, um_per_px=0.5, hd=True, bin_um=2.0)
    mol = read_molecular(_scanpy_h5ad(tmp_path / "hd.h5ad", {"slide1": {"bin_size_um": 2.0}}, hd))
    assert mol.platform == "visium_hd" and mol.unit == "bins" and mol.layer_um_per_px == pytest.approx(0.5, rel=1e-6)
    declared = read_molecular(_scanpy_h5ad(tmp_path / "mpp.h5ad", {"V": {}}, microns_per_pixel=0.4))
    assert declared.layer_um_per_px == pytest.approx(0.4)


def test_several_libraries_are_asked_for_by_name_and_answered_with_table(tmp_path):
    path = _scanpy_h5ad(tmp_path / "two.h5ad", {"A": {}, "B": {}})
    with pytest.raises(readers.ReaderError, match="several libraries") as info:
        read_molecular(path)
    assert "A, B" in str(info.value) and _action_named(" ".join(str(info.value).split()))
    assert read_molecular(path, table_name="B").platform == "visium"
    with pytest.raises(readers.ReaderError, match="no library named"):
        read_molecular(path, table_name="C")


def test_visium_scale_factors_without_a_pixel_size_are_refused_in_one_sentence(tmp_path):
    path = tmp_path / "bare.h5ad"
    with h5py.File(path, "w") as f:
        f.create_group("obs")
        f.create_dataset("X", data=np.zeros((40, 2)))
        f.create_group("obsm").create_dataset("spatial", data=XY)
        f.create_group("uns").create_group("spatial").create_group("lib").create_group("scalefactors").create_dataset(
            "tissue_hires_scalef", data=0.1)
    with pytest.raises(readers.ReaderError, match="cannot be found") as info:
        read_molecular(path)
    assert _action_named(" ".join(str(info.value).split()))


def test_an_h5ad_without_uns_spatial_keeps_micrometres_only_when_they_fit_the_image_and_otherwise_asks(tmp_path):
    mol = read_molecular(_h5ad(tmp_path / "plain.h5ad", {"spatial": XY}))
    assert mol.unit_unstated
    check_coordinate_unit(mol, (400.0, 300.0))
    assert not mol.unit_unstated and any(n.startswith("Coordinate unit: not stated by the file") and "fit the image" in n for n in mol.notes)
    big = read_molecular(_h5ad(tmp_path / "big.h5ad", {"spatial": XY * 5000}))
    with pytest.raises(InputError, match="not stated") as info:
        check_coordinate_unit(big, (400.0, 300.0))
    message = " ".join(str(info.value).split())
    assert "--coordinate-um-per-px" in message and _action_named(message) and "\n" not in str(info.value)
    given = read_molecular(_h5ad(tmp_path / "big2.h5ad", {"spatial": XY * 5000}), coordinate_um_per_px=0.0001)
    check_coordinate_unit(given, (400.0, 300.0))
    assert np.allclose(given.xy, XY * 0.5) and any("as given with --coordinate-um-per-px" in n for n in given.notes)


def test_a_unit_the_file_states_is_used_and_pixels_without_a_size_are_refused(tmp_path):
    path = tmp_path / "unit.h5ad"
    _h5ad(path, {"spatial": XY * 5000})
    with h5py.File(path, "a") as f:
        f["obsm"]["spatial"].attrs["unit"] = "micrometer"
    mol = read_molecular(path)
    assert not mol.unit_unstated and any("as the file states" in n for n in mol.notes)
    with h5py.File(path, "a") as f:
        f["obsm"]["spatial"].attrs["unit"] = "pixel"
    with pytest.raises(readers.ReaderError, match="not how large a pixel is") as info:
        read_molecular(path)
    assert _action_named(" ".join(str(info.value).split()))


def _sdata_with_element(root: Path, scale: float | None, unit: str | None) -> Path:
    top = zarr.open_group(str(root), mode="w", zarr_format=2)
    table = top.create_group("tables").create_group("table_cells")
    table.attrs["spatialdata_attrs"] = {"region": "cell_labels", "region_key": "region", "instance_key": "cell_id"}
    table.create_group("obsm").create_array("spatial", data=XY)
    element = top.create_group("labels").create_group("cell_labels")
    axes = [{"name": "y", "type": "space"}, {"name": "x", "type": "space"}]
    if unit:
        axes = [{**a, "unit": unit} for a in axes]
    transforms = [] if scale is None else [{"type": "scale", "scale": [scale, scale], "input": {"name": "intrinsic"},
                                            "output": {"name": "global"}}]
    element.attrs["multiscales"] = [{"axes": axes, "coordinateTransformations": transforms, "datasets": []}]
    return root


def test_a_spatialdata_element_transformation_and_stated_unit_are_used(tmp_path):
    mol = read_molecular(_sdata_with_element(tmp_path / "a.zarr", 0.2125, "micrometer"))
    assert np.allclose(mol.xy, XY * 0.2125) and not mol.unit_unstated
    assert any("scale transformation" in n and "0.2125" in n for n in mol.notes) and any("as the file states" in n for n in mol.notes)
    unitless = read_molecular(_sdata_with_element(tmp_path / "b.zarr", 0.2125, None))
    assert np.allclose(unitless.xy, XY * 0.2125) and unitless.unit_unstated
    bare = read_molecular(_sdata_with_element(tmp_path / "c.zarr", None, None))
    assert np.allclose(bare.xy, XY) and bare.unit_unstated
    with pytest.raises(InputError, match="not stated"):
        check_coordinate_unit(read_molecular(_sdata_with_element(tmp_path / "d.zarr", 100.0, None)), (400.0, 300.0))


def _gz_json(path: Path, doc: dict) -> Path:
    import gzip
    import json

    with gzip.open(path, "wt") as out:
        out.write(json.dumps(doc))
    return path


def _hd_table(folder: Path, name: str, bin_um: float, gz: bool = False, um_per_px: float = 0.5) -> Path:
    import gzip

    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    frame = lattice(n_rows=12, n_cols=24, um_per_px=um_per_px, hd=True, bin_um=bin_um)
    if gz:
        frame.to_parquet(folder / "tmp.parquet", index=False)
        with gzip.open(path, "wb") as out:
            out.write((folder / "tmp.parquet").read_bytes())
        (folder / "tmp.parquet").unlink()
    else:
        frame.to_parquet(path, index=False)
    return path


def test_scale_factors_shipped_gzipped_are_found_by_prefix_and_read_with_or_without_the_option(tmp_path):
    folder = tmp_path / "spatial"
    positions = _hd_table(folder, "slide1_2um_tissue_positions.parquet.gz", 2.0, gz=True)
    sf = _gz_json(folder / "slide1_2um_scalefactors_json.json.gz", {"bin_size_um": 2.0, "tissue_hires_scalef": 0.1})
    mol = read_molecular(positions)
    assert mol.platform == "visium_hd" and mol.files.scalefactors == sf and any("scalefactors_json.json.gz" in n for n in mol.notes)
    assert read_molecular(folder).files.scalefactors == sf
    assert readers.read_scalefactors(sf)["bin_size_um"] == 2.0
    elsewhere = _gz_json(tmp_path / "named.json.gz", {"bin_size_um": 2.0, "tissue_hires_scalef": 0.1})
    (sf).unlink()
    assert read_molecular(positions, scalefactors_file=elsewhere).files.scalefactors == elsewhere


def test_a_gzipped_loupe_json_is_read_as_a_loupe_file(tmp_path):
    from tissuetie.inputs import _alignment_files
    from tissuetie.propose.supplied import Files

    files = Files()
    _alignment_files(_gz_json(tmp_path / "alignment.json.gz", {"oligo": []}), files)
    assert files.loupe is not None
    with pytest.raises(readers.ReaderError, match="not a Loupe alignment file"):
        readers.read_loupe(files.loupe)


def _binned_outputs(root: Path, sizes=(2, 8, 16), gz=False) -> Path:
    import json

    for size in sizes:
        spatial = root / "binned_outputs" / f"square_{size:03d}um" / "spatial"
        _hd_table(spatial, "tissue_positions.parquet", float(size), um_per_px=0.5)
        (spatial / "scalefactors_json.json").write_text(json.dumps({"bin_size_um": float(size), "tissue_hires_scalef": 0.1}))
    return root


def test_a_visium_hd_output_folder_is_one_command_and_uses_the_finest_bin_size_unless_asked(tmp_path):
    root = _binned_outputs(tmp_path / "outs")
    for given in (root, root / "binned_outputs"):
        mol = read_molecular(given)
        assert mol.platform == "visium_hd" and mol.files.positions.parent.parent.name == "square_002um"
        assert any("finest of 2, 8, 16 um" in n and "--bin-size" in n for n in mol.notes)
    eight = read_molecular(root, bin_size_um=8.0)
    assert eight.files.positions.parent.parent.name == "square_008um" and any("as asked with --bin-size" in n for n in eight.notes)
    with pytest.raises(InputError, match="no positions table for a bin size of 4") as info:
        read_molecular(root, bin_size_um=4.0)
    assert _action_named(" ".join(str(info.value).split()))
    only = read_molecular(_binned_outputs(tmp_path / "single", sizes=(8,)))
    assert only.files.positions.parent.parent.name == "square_008um"
    assert read_molecular(root / "binned_outputs" / "square_016um").files.positions.parent.parent.name == "square_016um"


def test_a_geo_folder_with_several_bin_sizes_takes_the_finest_and_refuses_two_slides_of_one_size(tmp_path):
    import json

    folder = tmp_path / "spatial"
    for size in (2, 8):
        _hd_table(folder, f"slide1_{size}um_tissue_positions.parquet.gz", float(size), gz=True)
        _gz_json(folder / f"slide1_{size}um_scalefactors_json.json.gz", {"bin_size_um": float(size), "tissue_hires_scalef": 0.1})
    mol = read_molecular(folder)
    assert mol.files.positions.name == "slide1_2um_tissue_positions.parquet.gz" and mol.layer_um_per_px == pytest.approx(0.5, rel=1e-6)
    _hd_table(folder, "slide2_2um_tissue_positions.parquet.gz", 2.0, gz=True)
    with pytest.raises(InputError, match="for the bin size of 2 um") as info:
        read_molecular(folder)
    assert _action_named(" ".join(str(info.value).split()))
    assert json is not None


def test_a_rotated_layer_whose_range_fits_the_image_with_its_axes_swapped_is_accepted_and_says_so(tmp_path):
    corner = np.array([[4.16, 11.9], [10552.0, 4350.0], [5000.0, 2000.0]])
    mol = read_molecular(_h5ad(tmp_path / "sdata_lung_s1.h5ad", {"spatial": np.vstack([corner, np.tile(corner[2], (37, 1))])}))
    check_coordinate_unit(mol, (4246.0, 10774.0))
    assert not mol.unit_unstated and any("swapped" in n and "fitted transposed" in n for n in mol.notes)
    straight = read_molecular(_h5ad(tmp_path / "s2.h5ad", {"spatial": np.vstack([corner[:, ::-1], np.tile(corner[2][::-1], (37, 1))])}))
    check_coordinate_unit(straight, (4246.0, 10774.0))
    assert not any("transposed" in n for n in straight.notes)
    neither = read_molecular(_h5ad(tmp_path / "s3.h5ad", {"spatial": corner * 3}))
    with pytest.raises(InputError, match="in either axis order") as info:
        check_coordinate_unit(neither, (4246.0, 10774.0))
    assert "--coordinate-um-per-px" in str(info.value)


def test_a_cell_ranger_matrix_is_named_as_a_count_matrix_without_positions(tmp_path):
    path = tmp_path / "filtered_feature_bc_matrix.h5"
    with h5py.File(path, "w") as f:
        m = f.create_group("matrix")
        for key, value in {"barcodes": np.array([b"AAAC-1", b"AAAG-1"]), "data": np.ones(3), "indices": np.arange(3),
                           "indptr": np.array([0, 1, 3]), "shape": np.array([3, 2])}.items():
            m.create_dataset(key, data=value)
        m.create_group("features")
    with pytest.raises(readers.ReaderError) as info:
        read_molecular(path)
    message = " ".join(str(info.value).split())
    assert "10x Cell Ranger count matrix" in message and "no positions" in message and "spatial folder" in message
    assert _action_named(message) and "AnnData" not in message
