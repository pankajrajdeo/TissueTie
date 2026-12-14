import json
import sys

import numpy as np
import pytest

from tissuetie import apply_transform, demo, read_project, read_record
from tissuetie.cli import main
from tissuetie.project import ProjectError, export


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sd") / "demo"
    demo.write_demo(folder)
    out = folder / "project"
    assert main(["align", str(folder / demo.SPOTS), "--image", str(folder / demo.SLIDE), "--out", str(out), "--section", "spots"]) == 0
    assert main(["align", str(folder / demo.CELLS), "--image", str(folder / demo.SLIDE), "--out", str(out), "--section", "cells"]) == 0
    return out


def test_without_spatialdata_the_export_says_how_to_install_it_and_writes_nothing(project, tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "spatialdata", None)
    with pytest.raises(ProjectError, match=r"spatialdata is not installed.*Install it with .*spatialdata"):
        export(project, "spatialdata", tmp_path / "out", sections=["spots"])
    assert not list((tmp_path / "out").glob("*.zarr"))


def test_the_object_holds_the_image_the_points_and_the_stored_affine_between_them(project, tmp_path):
    pytest.importorskip("spatialdata")
    from spatialdata import read_zarr, transform
    from spatialdata.transformations import Scale, get_transformation

    [path] = export(project, "spatialdata", tmp_path, sections=["spots"])
    assert path.name == "spots_layer.zarr"
    sdata = read_zarr(str(path))
    assert set(sdata.coordinate_systems) == {"layer_um", "tissue_um"}
    he_um = read_project(project)["pairs"][0]["he_um_per_px"]
    scale = get_transformation(sdata["he"], to_coordinate_system="tissue_um")
    assert isinstance(scale, Scale) and np.allclose(scale.to_affine_matrix(("x", "y"), ("x", "y")), np.diag([he_um, he_um, 1.0]))
    assert len(list(sdata["he"].keys())) == 4
    record = read_record(project, "spots")
    matrix = get_transformation(sdata["points"], to_coordinate_system="tissue_um").to_affine_matrix(("x", "y"), ("x", "y"))
    assert np.allclose(matrix, np.vstack([record["matrix"], [0, 0, 1]]))
    layer = sdata["points"].compute()
    placed = transform(sdata["points"], to_coordinate_system="tissue_um").compute()
    assert np.allclose(placed[["x", "y"]].to_numpy(), apply_transform(record, layer[["x", "y"]].to_numpy()), atol=1e-6)
    assert {"id", "window_state"} <= set(layer.columns) and len(sdata["discs"]) == len(layer)
    attrs = sdata.attrs["tissuetie"]
    assert attrs["tier"] == "tissue_verified" and attrs["residual_um"] == record["residual_um"]


def test_a_cell_layer_has_points_and_no_discs_and_a_pending_section_is_refused(project, tmp_path):
    pytest.importorskip("spatialdata")
    from spatialdata import read_zarr

    [path] = export(project, "spatialdata", tmp_path, sections=["cells"])
    sdata = read_zarr(str(path))
    assert "points" in sdata.points and "discs" not in sdata.shapes
    stored = project / "sections" / "cells" / "layer" / "transform.json"
    doc = json.loads(stored.read_text(encoding="utf-8"))
    pending = {**doc, "tier": "pending"}
    original = stored.read_text(encoding="utf-8")
    stored.write_text(json.dumps(pending), encoding="utf-8")
    try:
        with pytest.raises(ProjectError, match="not exported"):
            export(project, "spatialdata", tmp_path / "second", sections=["cells"])
    finally:
        stored.write_text(original, encoding="utf-8")
