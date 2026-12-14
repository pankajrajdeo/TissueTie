import json
import shutil
from types import SimpleNamespace

import imagecodecs
import numpy as np
import pandas as pd
import pytest
import tifffile

from tissuetie.apply import window_states
from tissuetie.project import pair_files, read_record
from tissuetie.serve import jobs as jobs_module
from tissuetie.serve import pairs
from tissuetie.serve.pairs import Cache
from test_one_codec import _client, warped  # noqa: F401
from test_project_state import _entry, _window_project
from test_serve import TOKEN, made  # noqa: F401


class _Pyramid:
    n_levels = 1
    level_shapes = [(8, 8)]

    def level_um_per_px_xy(self, i):
        return (1.0, 3.0)

    def level_um_per_px(self, i):
        return 1.0


def test_the_overlay_tile_reads_the_reference_at_the_level_spacing_of_each_axis():
    rows = np.arange(100, dtype=np.uint8) * 2
    image = np.repeat(rows[:, None, None], 3, axis=2).repeat(100, axis=1)
    ref = SimpleNamespace(image=image, origin_um=(0.0, 0.0), um_per_px=1.0)
    pair = SimpleNamespace(display=lambda: True, doc={"matrix": [[1, 0, 0], [0, 1, 0]]}, pyramid=lambda: _Pyramid(),
                           supplied=lambda: SimpleNamespace(reference=ref))
    tile = imagecodecs.jpeg_decode(pairs.reference_tile(pair, 0, 0, 0))
    assert abs(int(tile[2, 2, 0]) - 2 * round(2.5 * 3.0 - 0.5)) <= 4
    assert abs(int(tile[2, 2, 0]) - 2 * round(2.5 - 0.5)) > 4


def _window_project_with_image(tmp_path, entries, extent_px=4000):
    out = _window_project(tmp_path, entries)
    image = tmp_path / "slide.tif"
    tifffile.imwrite(image, np.zeros((extent_px, extent_px, 3), np.uint8), photometric="rgb")
    project = json.loads((out / "project.json").read_text())
    project["pairs"][0]["tissue_image"] = str(image)
    (out / "project.json").write_text(json.dumps(project))
    return out


def test_a_point_past_the_upper_edge_is_outside_whatever_set_its_window_belongs_to(tmp_path):
    from tissuetie.propose.nucleus_density import FIT, REPORT, in_part

    cells = [(cx, cy) for cx in range(40) for cy in range(40)]
    fit = next(c for c in cells if in_part(*c, FIT))
    report = next(c for c in cells if in_part(*c, REPORT))
    entries = [_entry(*fit, "measured", set="fit"), _entry(*report, "measured", report=True, set="report")]
    out = _window_project_with_image(tmp_path, entries)
    past_in_report = next((cx, cy) for cx, cy in cells if cx >= 15 and in_part(cx, cy, REPORT))
    past_in_fit = next((cx, cy) for cx, cy in cells if cx >= 15 and in_part(cx, cy, FIT))
    past_in_select = next((cx, cy) for cx, cy in cells if cx >= 15 and not in_part(cx, cy, FIT) and not in_part(cx, cy, REPORT))
    pts = np.array([[(c[0] + 0.5) * 160, (c[1] + 0.5) * 160] for c in (past_in_report, past_in_fit, past_in_select)])
    assert pts[:, 0].min() > 2000
    states, _ = window_states(out / "sections" / "S" / "layer", pts)
    assert states == ["outside", "outside", "outside"]


def _fake_align(root, doc):
    def align(out, **kwargs):
        return doc

    return align


def test_allow_warp_off_leaves_no_warp_in_the_stored_record_and_the_tier_is_measured_again(warped, monkeypatch):
    folder = warped.root / "sections" / "S1" / "layer"
    stored = json.loads((folder / "transform.json").read_text())
    assert stored["warp"]
    monkeypatch.setattr(jobs_module, "align_pair", _fake_align(warped.root, stored))
    cache = Cache()
    warped.put("/api/settings", json={"project": warped.pid, "values": {"methods.allow_warp": True}})
    jobs_module.propose_work(warped.root, cache)("S1", "layer", lambda m: None)
    assert json.loads(pair_files(folder)[0].read_text()).get("warp")
    warped.put("/api/settings", json={"project": warped.pid, "values": {"methods.allow_warp": False}})
    jobs_module.propose_work(warped.root, cache)("S1", "layer", lambda m: None)
    doc = read_record(warped.root, "S1")
    assert "warp" not in doc and "post" not in doc and doc["residual_um"] is not None
    assert doc["history"][-1]["kind"] == "re-run" or doc["history"][-1]["kind"] == "correction"
    assert pair_files(folder)[0].parent.parent.name == "revisions"


def test_a_list_of_proposers_is_refused_because_the_order_is_not_something_a_run_can_change(warped):
    r = warped.post(f"/api/projects/{warped.pid}/propose", json={"items": [{"section": "S1", "layer": "layer"}],
                                                                 "proposers": ["footprint"]})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid"
    shown = warped.get("/api/settings").json()
    assert "proposers" not in shown["available"]
    assert "methods.proposers" not in shown["values"] and "methods.proposers" not in shown["defaults"]
    assert all(f["key"] != "methods.proposers" for f in shown["fields"])
    refused = warped.put("/api/settings", json={"project": warped.pid, "values": {"methods.proposers": ["footprint"]}})
    assert refused.status_code == 400 and "methods.proposers" in refused.json()["error"]["fields"]


def test_a_wrong_stored_frame_is_measured_against_the_image_keypoints_and_not_against_itself(made, monkeypatch, tmp_path):
    root = tmp_path / "project"
    shutil.copytree(made["out"], root)
    c = _client(root, monkeypatch, tmp_path)
    base = f"/api/projects/{c.pid}/sections/S1/layer"
    folder = root / "sections" / "S1" / "layer"
    doc = json.loads((folder / "transform.json").read_text())
    doc["matrix"][0][2] += 3000.0
    (folder / "transform.json").write_text(json.dumps(doc))
    r = c.post(f"{base}/preview", json={"correction": {"nudge_um": [0, 0]}})
    assert r.status_code == 200
    m = r.json()
    assert m["residual_um"] is not None and m["residual_um"] > 1000 and m["tier"] == "pending"
