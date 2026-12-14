import hashlib
import json

import cv2
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from tissuetie import audit
from tissuetie.cli import main
from tissuetie.serve.app import create_app
from synthetic_registration import UM, W, make_slide, mirror, render_reference, spot_layer

TOKEN = "t" * 24


@pytest.fixture(scope="module")
def inputs(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("audit")
    slide = make_slide(tmp)
    true = mirror(W * UM)
    ref, _ = render_reference(slide, true)
    xy = spot_layer(slide, true)
    pd.DataFrame({"x": xy[:, 0], "y": xy[:, 1]}).to_csv(tmp / "spots.csv", index=False)
    cv2.imwrite(str(tmp / "ref.png"), cv2.cvtColor(ref, cv2.COLOR_RGB2BGR))
    yield tmp, slide
    slide["pyr"].close()


def run(tmp, slide, out, *extra):
    argv = ["--threads", "1", "align", str(tmp / "spots.csv"), "--image", str(slide["path"]), "--reference",
            str(tmp / "ref.png"), "--reference-um-per-px", "2.0", "--unit", "spots", "--out", str(out), "--section", "S1", *extra]
    assert main(argv) == 0


def doc_of(out):
    return json.loads((out / "sections" / "S1" / "layer" / "transform.json").read_text())


def test_a_small_file_is_hashed_whole_and_a_large_one_is_labelled_partial(tmp_path, monkeypatch):
    f = tmp_path / "x.bin"
    data = bytes(range(256)) * 40
    f.write_bytes(data)
    full = audit.digest(f)
    assert full["scope"] == "full" and full["sha256"] == hashlib.sha256(data).hexdigest() and full["size"] == len(data)
    monkeypatch.setattr(audit, "PARTIAL_BYTES", 1024)
    part = audit.digest(f, "auto", limit_bytes=2000)
    assert part["scope"] == "partial" and part["sha256"] is None and "--hash full" in part["note"]
    assert part["sha256_first_64MB"] == hashlib.sha256(data[:1024]).hexdigest()
    assert part["sha256_last_64MB"] == hashlib.sha256(data[-1024:]).hexdigest()
    assert audit.digest(f, "full", limit_bytes=2000)["scope"] == "full"


def test_a_record_carries_hashes_versions_seed_settings_threads_and_the_command(inputs, tmp_path):
    tmp, slide = inputs
    out = tmp_path / "p"
    run(tmp, slide, out, "--seed", "3")
    doc = doc_of(out)
    a = doc["audit"]
    paths = {i["path"]: i for i in a["inputs"]}
    image = paths[str(slide["path"].resolve())]
    assert image["sha256"] == hashlib.sha256(slide["path"].read_bytes()).hexdigest() and image["scope"] == "full"
    assert any(p.endswith("spots.csv") for p in paths) and any(p.endswith("ref.png") for p in paths)
    run_ = a["run"]
    assert run_["seed"] == 3 and run_["threads"]["threads"] == 1 and run_["threads"]["source"] == "--threads"
    assert run_["command"][:3] == ["tissuetie", "--threads", "1"] and "--seed" in run_["command"]
    assert run_["settings"]["nucleus_residual_um"] and "config" in run_["settings"]
    assert run_["versions"]["numpy"] and run_["versions"]["tissuetie"] and run_["by"]
    project = json.loads((out / "project.json").read_text())
    assert project["audit"]["runs"][0]["command"] == run_["command"] and project["audit"]["versions"] == run_["versions"]
    assert project["pairs"][0]["inputs"] == a["inputs"]


def test_two_runs_with_the_same_inputs_seed_and_one_thread_give_identical_matrices(inputs, tmp_path):
    tmp, slide = inputs
    run(tmp, slide, tmp_path / "a")
    run(tmp, slide, tmp_path / "b")
    a, b = doc_of(tmp_path / "a"), doc_of(tmp_path / "b")
    assert json.dumps(a["matrix"]) == json.dumps(b["matrix"])
    assert a["residual_um"] == b["residual_um"] and a["tier"] == b["tier"]
    assert a["audit"]["inputs"] == b["audit"]["inputs"]


def test_a_second_run_appends_and_the_first_entry_stays_readable(inputs, tmp_path):
    tmp, slide = inputs
    out = tmp_path / "p"
    run(tmp, slide, out)
    first = doc_of(out)
    run(tmp, slide, out, "--why", "the slide was rescanned")
    second = doc_of(out)
    assert [h["kind"] for h in second["history"]] == ["align", "re-run"]
    assert second["history"][0] == first["history"][0]
    assert second["history"][1]["why"] == "the slide was rescanned" and second["history"][1]["by"]
    assert len(json.loads((out / "project.json").read_text())["audit"]["runs"]) == 2


def test_a_correction_and_a_decision_are_appended_never_overwritten(inputs, tmp_path, monkeypatch):
    tmp, slide = inputs
    out = tmp_path / "p"
    run(tmp, slide, out)
    monkeypatch.setenv("TISSUETIE_CONFIG_DIR", str(tmp_path / "user"))
    c = TestClient(create_app(token=TOKEN), headers={"x-tissuetie-token": TOKEN})
    pid = c.post("/api/projects/open", json={"path": str(out)}).json()["id"]
    base = f"/api/projects/{pid}/sections/S1/layer"
    assert c.post(f"{base}/decision", json={"decision": "accepted", "note": "looks right"}).status_code == 200
    before = doc_of(out)
    r = c.post(f"{base}/save", json={"correction": {"nudge_um": [1, 0]}, "why": "one spot looked off"})
    assert r.status_code == 200
    after = doc_of(out)
    assert after["history"][0] == before["history"][0]
    entry = after["history"][-1]
    assert entry["kind"] == "correction" and entry["why"] == "one spot looked off" and entry["by"] and entry["at"]
    assert entry["replaced_decision"]["decision"] == "accepted" and entry["replaced_decision"]["note"] == "looks right"
    assert after["audit"] == before["audit"]
