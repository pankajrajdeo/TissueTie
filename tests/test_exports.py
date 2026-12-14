import json
import re

import cv2
import numpy as np
import pandas as pd
import pytest

from tissuetie import project
from tissuetie.cli import main
from tissuetie.export import COORDINATE_CONVENTION, EXPLORER_CONVENTION
from tissuetie.hints import install_hint

HE_UM = 0.5
CELLS = pd.DataFrame({"cell_id": ["a", "b", "c"], "x": [100.25, 200.0, 300.0], "y": [60.25, 80.0, 90.0]})


def _doc(name, tier, residual=2.0):
    return {"section": name, "layer": "layer", "unit": "cell", "tier": tier, "residual_um": residual, "fitted_um": None,
            "proposer": "x", "source": "proposed", "status": "verified", "reasons": [], "matrix": [[1, 0, 0], [0, 1, 0]],
            "tissuetie_version": "0.0.0"}


def _project(tmp_path, tiers=(("good", "tissue_verified", 2.0),), window_map=()):
    root = tmp_path / "proj"
    image = tmp_path / "he.png"
    cv2.imwrite(str(image), np.full((600, 800, 3), 200, np.uint8))
    table = tmp_path / "cells.csv"
    CELLS.to_csv(table, index=False)
    pairs = []
    for name, tier, residual in tiers:
        folder = root / "sections" / name / "layer"
        folder.mkdir(parents=True)
        (folder / "transform.json").write_text(json.dumps(_doc(name, tier, residual)))
        (folder / "measurement.json").write_text(json.dumps({"measurement": {"window_map": list(window_map)}}))
        pairs.append({"section": name, "layer": "layer", "platform": "cell_table", "unit": "cells", "n_points": 3,
                      "he_um_per_px": HE_UM, "reference_um_per_px": 0.2125, "molecular": str(table), "tissue_image": str(image)})
    (root / "project.json").write_text(json.dumps({"name": "p", "pairs": pairs, "created_at": "x"}))
    return root


def _geojson(tmp_path, **kw):
    root = _project(tmp_path, **kw)
    assert main(["export", str(root), "--kind", "geojson", "--out", str(tmp_path / "o")]) == 0
    return root, json.loads((tmp_path / "o" / "good_layer.geojson").read_text())


def test_geojson_holds_the_points_in_pixels_of_the_tissue_image_and_states_the_convention(tmp_path):
    _, doc = _geojson(tmp_path)
    assert doc["type"] == "FeatureCollection"
    coords = [f["geometry"]["coordinates"] for f in doc["features"]]
    assert coords == [[200.5, 120.5], [400.0, 160.0], [600.0, 180.0]]
    assert [f["properties"]["id"] for f in doc["features"]] == ["a", "b", "c"]
    assert doc["tissuetie"]["coordinate_convention"] == COORDINATE_CONVENTION
    assert doc["tissuetie"]["tier"] == "tissue_verified" and doc["tissuetie"]["he_um_per_px"] == HE_UM
    assert {f["properties"]["window_state"] for f in doc["features"]} == {"not_listed"}


def test_the_transforms_and_the_explorer_matrix_state_their_pixel_convention(tmp_path):
    root = _project(tmp_path)
    (tmp_path / "t").mkdir()
    [path] = project.export(root, "transforms", tmp_path / "t")
    assert json.loads(path.read_text())["coordinate_convention"] == COORDINATE_CONVENTION
    [csv] = project.export(root, "explorer_csv", tmp_path / "e", log=lambda m: None)
    assert json.loads(csv.with_name(csv.name + ".json").read_text())["pixel_convention"] == EXPLORER_CONVENTION


def test_a_section_that_is_not_tiered_is_refused_by_name_for_geojson_and_anndata(tmp_path):
    root = _project(tmp_path, tiers=(("good", "tissue_verified", 2.0), ("bad", "pending", 400.0)))
    for kind in ("geojson", "anndata"):
        with pytest.raises(project.ExportRefused, match=r"bad/layer: not exported"):
            project.export(root, kind, tmp_path / "o", sections=["bad"])
    written = project.export(root, "geojson", tmp_path / "o2", log=lambda m: None)
    assert [p.name for p in written] == ["good_layer.geojson", "NOT_EXPORTED.txt"]


def test_the_points_cannot_be_exported_when_their_source_is_gone_and_the_error_names_it(tmp_path):
    root = _project(tmp_path)
    (tmp_path / "cells.csv").unlink()
    with pytest.raises(project.ProjectError, match=r"good/layer: the molecular data .*cells\.csv is no longer there"):
        project.export(root, "geojson", tmp_path / "o")


anndata = pytest.importorskip("anndata")


def test_anndata_holds_what_scanpy_and_squidpy_read_for_one_section(tmp_path):
    root = _project(tmp_path)
    assert main(["export", str(root), "--kind", "anndata", "--out", str(tmp_path / "o")]) == 0
    a = anndata.read_h5ad(tmp_path / "o" / "good_layer.h5ad")
    assert list(a.obs_names) == ["a", "b", "c"] and a.n_vars == 0
    assert np.allclose(a.obsm["spatial"], [[200.5, 120.5], [400.0, 160.0], [600.0, 180.0]])
    assert np.allclose(a.obsm["spatial_um"], CELLS[["x", "y"]].to_numpy())
    block = a.uns["spatial"]["good"]
    assert block["images"]["hires"].ndim == 3 and block["scalefactors"]["tissue_hires_scalef"] == pytest.approx(1.0)
    assert block["scalefactors"]["spot_diameter_fullres"] > 0
    assert a.uns["tissuetie"]["tier"] == "tissue_verified" and a.uns["tissuetie"]["tissuetie_version"]
    assert a.uns["tissuetie"]["coordinate_convention"] == COORDINATE_CONVENTION
    assert set(a.obs["window_state"]) == {"not_listed"}


def test_anndata_leaves_the_image_out_when_the_project_forbids_showing_it(tmp_path):
    root = _project(tmp_path)
    doc = json.loads((root / "project.json").read_text())
    (root / "project.json").write_text(json.dumps({**doc, "display_images": False}))
    [path] = project.export(root, "anndata", tmp_path / "o")
    a = anndata.read_h5ad(path)
    assert "images" not in a.uns["spatial"]["good"] and "forbid" in a.uns["tissuetie"]["image"]


def test_anndata_without_the_package_says_which_extra_to_install(tmp_path, monkeypatch):
    root = _project(tmp_path)
    monkeypatch.setitem(__import__("sys").modules, "anndata", None)
    with pytest.raises(project.ProjectError, match=re.escape(install_hint("anndata"))):
        project.export(root, "anndata", tmp_path / "o")
