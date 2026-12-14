import json

import cv2
import numpy as np
import pandas as pd
import pytest

from tissuetie.cli import main
from synthetic_registration import UM, W, make_slide, mirror, render_reference, spot_layer


@pytest.fixture(scope="module")
def slide(tmp_path_factory):
    s = make_slide(tmp_path_factory.mktemp("cli"))
    yield s
    s["pyr"].close()


def _png(path, image):
    cv2.imwrite(str(path), cv2.cvtColor(image, cv2.COLOR_RGB2BGR) if image.ndim == 3 else image)
    return path


def test_align_and_export_on_plain_files(slide, tmp_path, capsys):
    true = mirror(W * UM)
    ref, origin = render_reference(slide, true)
    assert max(abs(origin[0]), abs(origin[1])) < 1e-6
    xy = spot_layer(slide, true)
    table = tmp_path / "spots.csv"
    pd.DataFrame({"x": xy[:, 0], "y": xy[:, 1]}).to_csv(table, index=False)
    out = tmp_path / "project"
    code = main(["align", str(table), "--image", str(slide["path"]), "--reference", str(_png(tmp_path / "ref.png", ref)),
                 "--reference-um-per-px", "2.0", "--unit", "spots", "--out", str(out), "--section", "S1"])
    assert code == 0
    doc = json.loads((out / "sections" / "S1" / "layer" / "transform.json").read_text())
    assert doc["tier"] == "tissue_verified" and doc["residual_um"] is not None
    assert doc["unit"] == "spot" and doc["proposer"] and doc["tissuetie_version"]
    assert doc["limits"] == {"nucleus_um": 3, "tissue_um": 28, "region_um": 100} and doc["measurement_kind"] == "image keypoints"
    assert np.allclose(np.asarray(doc["matrix"]), true[:2], atol=2.0)
    assert (out / "sections" / "S1" / "layer" / "measurement.json").is_file()
    project = json.loads((out / "project.json").read_text())
    assert project["pairs"][0]["n_points"] == len(xy) and project["pairs"][0]["he_um_per_px"] == pytest.approx(UM)
    summary = pd.read_csv(out / "summary.tsv", sep="\t")
    assert list(summary.tier) == ["tissue_verified"]
    assert not any(p.parent == slide["path"].parent for p in out.rglob("*"))
    assert main(["export", str(out), "--kind", "transforms"]) == 0
    assert json.loads((out / "exports" / "S1_layer.json").read_text())["tier"] == "tissue_verified"
    assert main(["export", str(out), "--kind", "summary", "--format", "csv", "--out", str(tmp_path / "x")]) == 0
    assert (tmp_path / "x" / "summary.csv").is_file()
    assert main(["export", str(out), "--kind", "explorer_csv"]) == 2
    assert "Explorer" in capsys.readouterr().err


def test_a_space_ranger_folder_is_read_with_its_scale_factors_and_hires_image(slide, tmp_path):
    true = mirror(W * UM)
    ref, _ = render_reference(slide, true)
    um_full, pitch = 0.5, 100.0
    h, w = slide["image"].shape[:2]
    inv = np.linalg.inv(true)
    mask, mum = slide["mask"].mask, slide["mask"].um_per_px
    rows = []
    for r, y in enumerate(np.arange(pitch, h * UM - pitch, pitch * np.sqrt(3) / 2)):
        for k, x in enumerate(np.arange(pitch + (r % 2) * pitch / 2, w * UM - pitch, pitch)):
            i, j = int(y / mum), int(x / mum)
            inside = i < mask.shape[0] and j < mask.shape[1] and bool(mask[i, j])
            lx, ly = np.array([x, y]) @ inv[:2, :2].T + inv[:2, 2]
            rows.append((f"AAAC{r:03d}{k:03d}-1", int(inside), r, 2 * k + r % 2, ly / um_full, lx / um_full))
    spatial = tmp_path / "outs" / "spatial"
    spatial.mkdir(parents=True)
    pd.DataFrame(rows, columns=["barcode", "in_tissue", "array_row", "array_col", "pxl_row_in_fullres",
                                "pxl_col_in_fullres"]).to_csv(spatial / "tissue_positions.csv", index=False)
    (spatial / "scalefactors_json.json").write_text(json.dumps({"tissue_hires_scalef": um_full / 2.0,
                                                               "spot_diameter_fullres": 110.0}))
    _png(spatial / "tissue_hires_image.png", ref)
    out = tmp_path / "project"
    assert main(["align", str(tmp_path / "outs"), "--image", str(slide["path"]), "--out", str(out)]) == 0
    doc = json.loads((out / "sections" / slide["path"].name.split(".")[0] / "layer" / "transform.json").read_text())
    project = json.loads((out / "project.json").read_text())
    assert project["pairs"][0]["platform"] == "visium"
    assert doc["tier"] == "tissue_verified"
    assert np.allclose(np.asarray(doc["matrix"]), true[:2], atol=2.0)


def test_a_missing_image_is_one_sentence_and_exit_status_2(tmp_path, capsys):
    table = tmp_path / "t.csv"
    pd.DataFrame({"x": [1.0], "y": [2.0]}).to_csv(table, index=False)
    assert main(["align", str(table), "--image", str(tmp_path / "none.tif"), "--out", str(tmp_path / "p")]) == 2
    assert "does not exist" in capsys.readouterr().err


def test_a_png_tissue_image_is_read_through_the_plain_reader(slide, tmp_path):
    true = mirror(W * UM)
    ref, _ = render_reference(slide, true)
    xy = spot_layer(slide, true)
    table = tmp_path / "spots.csv"
    pd.DataFrame({"x": xy[:, 0], "y": xy[:, 1]}).to_csv(table, index=False)
    png = _png(tmp_path / "he.png", slide["image"])
    out = tmp_path / "project"
    assert main(["align", str(table), "--image", str(png), "--um-per-px", str(UM), "--unit", "spots",
                 "--reference", str(_png(tmp_path / "ref.png", ref)), "--reference-um-per-px", "2.0",
                 "--out", str(out)]) == 0
    doc = json.loads((out / "sections" / "he" / "layer" / "transform.json").read_text())
    assert doc["tier"] == "tissue_verified" and np.allclose(np.asarray(doc["matrix"]), true[:2], atol=2.0)


def test_the_plain_reader_gives_the_pyramid_reads(slide, tmp_path):
    from tissuetie.pyramid import open_plain

    png = _png(tmp_path / "he.png", slide["image"])
    with open_plain(png, UM) as plain:
        assert (plain.height, plain.width) == slide["image"].shape[:2] and plain.um_per_px == UM
        assert plain.n_levels > 1
        assert np.array_equal(plain.read(10, 20, 30, 40), slide["image"][20:60, 10:40])
        thumb = plain.at_resolution(8.0)
        assert thumb.shape[0] == int(np.ceil(plain.height * UM / 8.0))


def test_serve_refuses_a_static_folder_without_an_app(tmp_path, capsys):
    assert main(["serve", "--static", str(tmp_path)]) == 2
    assert "index.html" in capsys.readouterr().err
