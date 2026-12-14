import json
import shutil

import numpy as np
import pandas as pd
import pytest
import zarr
from fastapi.testclient import TestClient

from tissuetie import demo, frames, project as project_module
from tissuetie.apply import apply_table
from tissuetie.cli import main
from tissuetie.project import pair_files, read_record, read_project
from tissuetie.serve.app import create_app
from tissuetie.transforms import apply_transform
from test_serve import TOKEN, made  # noqa: F401


def _client(root, monkeypatch, tmp_path):
    monkeypatch.setenv("TISSUETIE_CONFIG_DIR", str(tmp_path / "user"))
    c = TestClient(create_app(token=TOKEN), headers={"x-tissuetie-token": TOKEN})
    c.pid = c.post("/api/projects/open", json={"path": str(root)}).json()["id"]
    return c


def _points(c, base, frame="stored"):
    r = c.get(f"{base}/points", params={"frame": frame})
    n = int(r.headers["X-Point-Count"])
    return np.c_[np.frombuffer(r.content[:4 * n], "<f4"), np.frombuffer(r.content[4 * n:8 * n], "<f4")].astype(float)


def _warp_for(xy, rec):
    out = apply_transform(rec, xy)
    lo, hi = out.min(axis=0) - 200, out.max(axis=0) + 200
    gx, gy = np.meshgrid(np.linspace(lo[0], hi[0], 4), np.linspace(lo[1], hi[1], 4))
    controls = np.c_[gx.ravel(), gy.ravel()]
    shifts = np.random.default_rng(1).normal(0, 0.4, controls.shape)
    return {"kind": "thin_plate_spline", "controls": controls.tolist(), "shifts": shifts.tolist(), "smoothing": 50.0}


@pytest.fixture()
def warped(made, monkeypatch, tmp_path):
    root = tmp_path / "project"
    shutil.copytree(made["out"], root)
    folder = root / "sections" / "S1" / "layer"
    doc = json.loads((folder / "transform.json").read_text())
    xy = pd.read_csv(made["table"])[["x", "y"]].to_numpy(float)
    doc["warp"] = _warp_for(xy, {"matrix": np.vstack([doc["matrix"], [0, 0, 1]]).tolist()})
    (folder / "transform.json").write_text(json.dumps(doc))
    c = _client(root, monkeypatch, tmp_path)
    c.root, c.base, c.xy = root, f"/api/projects/{c.pid}/sections/S1/layer", xy
    return c


def test_a_nudged_warp_is_saved_with_its_nudge_and_apply_places_every_point_where_the_review_showed_it(warped, made):
    before = _points(warped, warped.base)
    r = warped.post(f"{warped.base}/save", json={"correction": {"nudge_um": [5, 0]}})
    assert r.status_code == 200, r.text
    after = _points(warped, warped.base)
    assert np.allclose(after - before, [5, 0], atol=0.01)
    out, _ = apply_table(warped.root, made["table"], section="S1", allow_pending=True, log=lambda m: None)
    placed = pd.read_csv(out)[["tissue_x_um", "tissue_y_um"]].to_numpy(float)
    assert np.allclose(placed, after, atol=0.01)
    doc = read_record(warped.root, "S1")
    assert doc["warp"] and doc["post"] is not None


def test_the_record_codec_reads_old_records_and_keeps_every_part_in_order():
    rng = np.random.default_rng(0)
    xy = rng.uniform(0, 1000, (20, 2))
    base = [[1.0, 0.02, 30.0], [-0.02, 1.0, -10.0], [0, 0, 1]]
    warp = _warp_for(xy, {"matrix": base})
    post = [[1, 0, 5.0], [0, 1, 0.0], [0, 0, 1]]
    old = {"matrix": base[:2], "warp": warp}
    assert np.allclose(apply_transform(frames.record_from_doc(old), xy), apply_transform({"base_matrix": base, "warp": warp}, xy))
    assert np.allclose(apply_transform(frames.record_from_doc({"matrix": base[:2]}), xy), apply_transform(base, xy))
    full = {"base_matrix": base, "warp": warp, "post": post}
    stored = frames.doc_fields(full)
    assert len(stored["matrix"]) == 2 and len(stored["post"]) == 2
    assert np.allclose(apply_transform(frames.record_from_doc(stored), xy), apply_transform(full, xy))
    flat = frames.doc_fields({"matrix": base, "post": post})
    assert "post" not in flat and np.allclose(apply_transform(frames.record_from_doc(flat), xy),
                                              apply_transform(np.asarray(post) @ np.asarray(base), xy))


def test_a_save_that_stops_before_the_manifest_switch_leaves_the_old_revision_readable(made, monkeypatch, tmp_path):
    root = tmp_path / "project"
    shutil.copytree(made["out"], root)
    c = _client(root, monkeypatch, tmp_path)
    folder = root / "sections" / "S1" / "layer"
    ok = c.post(f"/api/projects/{c.pid}/sections/S1/layer/save", json={"correction": {"nudge_um": [3, 0]}})
    assert ok.status_code == 200
    held = [p.read_text() for p in pair_files(folder)]

    def stop(*args, **kwargs):
        raise OSError("interrupted")

    monkeypatch.setattr(project_module, "switch_revision", stop)
    with pytest.raises(OSError):
        c.post(f"/api/projects/{c.pid}/sections/S1/layer/save", json={"correction": {"nudge_um": [9, 0]}})
    assert [p.read_text() for p in pair_files(folder)] == held
    assert json.loads(held[0])["saved"]["by"]
    assert len(list((folder / "revisions").iterdir())) == 1
    assert read_record(root, "S1")["source"] == "manual"


def test_a_save_writes_the_record_and_its_measurement_map_as_one_revision(made, monkeypatch, tmp_path):
    root = tmp_path / "project"
    shutil.copytree(made["out"], root)
    c = _client(root, monkeypatch, tmp_path)
    folder = root / "sections" / "S1" / "layer"
    old_map = json.loads((folder / "measurement.json").read_text())["measurement"]["window_map"]
    r = c.post(f"/api/projects/{c.pid}/sections/S1/layer/save", json={"correction": {"nudge_um": [40, 0]}})
    assert r.status_code == 200
    transform, measurement = pair_files(folder)
    assert transform.parent == measurement.parent and transform.parent.parent.name == "revisions"
    new_map = json.loads(measurement.read_text())["measurement"].get("window_map")
    assert json.loads(measurement.read_text())["start"]["matrix"]
    assert new_map != old_map
    again = c.get(f"/api/projects/{c.pid}/sections/S1/layer").json()
    assert again["source"] == "manual" and again["residual"]["unseen_um"] == json.loads(transform.read_text())["residual_um"]


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    folder = tmp_path_factory.mktemp("codec_sample") / "demo"
    assert main(["demo", str(folder)]) == 0
    return folder


def test_a_no_op_preview_of_a_nucleus_verified_section_keeps_its_tier(sample, monkeypatch, tmp_path):
    root = tmp_path / "project"
    assert main(["align", str(sample / demo.CELLS), "--image", str(sample / demo.SLIDE), "--out", str(root),
                 "--section", "cells"]) == 0
    stored = read_record(root, "cells")
    assert stored["tier"] == "nucleus_verified"
    c = _client(root, monkeypatch, tmp_path)
    base = f"/api/projects/{c.pid}/sections/cells/layer"
    r = c.post(f"{base}/preview", json={"correction": {"nudge_um": [0, 0]}})
    assert r.status_code == 200 and r.json()["tier"] == "nucleus_verified"
    saved = c.post(f"{base}/save", json={"correction": {"nudge_um": [0, 0]}})
    assert saved.json()["row"]["tier"] == "nucleus_verified"
    assert read_record(root, "cells")["tier"] == "nucleus_verified"


def test_a_two_table_container_aligned_with_table_opens_in_serve_and_serves_its_points(sample, monkeypatch, tmp_path):
    cells = pd.read_csv(sample / demo.CELLS / "cells.csv")[["x_centroid", "y_centroid"]].to_numpy(float)
    container = tmp_path / "two.zarr"
    top = zarr.open_group(str(container), mode="w", zarr_format=2)
    tables = top.create_group("tables")
    for name, xy in (("first", cells[:300] + 5000.0), ("second", cells)):
        tables.create_group(name).create_group("obsm").create_array("spatial", shape=xy.shape, dtype=xy.dtype)[:] = xy
    root = tmp_path / "project"
    assert main(["align", str(container), "--table", "second", "--coordinate-um-per-px", "1", "--image", str(sample / demo.SLIDE), "--out", str(root),
                 "--section", "S"]) == 0
    entry = read_project(root)["pairs"][0]
    assert entry["table_declared"] == "second" and entry["coordinate_um_per_px_declared"] == 1.0
    c = _client(root, monkeypatch, tmp_path)
    r = c.get(f"/api/projects/{c.pid}/sections/S/layer/points")
    assert r.status_code == 200 and int(r.headers["X-Point-Count"]) == len(cells)
