import json
import shutil

import numpy as np
import pytest
from fastapi.testclient import TestClient

from tissuetie.export import explorer_matrix
from tissuetie.project import read_project
from tissuetie.serve.app import create_app
from test_serve import TOKEN, made  # noqa: F401


@pytest.fixture()
def client(made, monkeypatch, tmp_path):
    monkeypatch.setenv("TISSUETIE_CONFIG_DIR", str(tmp_path / "user"))
    root = tmp_path / "project"
    shutil.copytree(made["out"], root)
    c = TestClient(create_app(token=TOKEN), headers={"x-tissuetie-token": TOKEN})
    c.pid = c.post("/api/projects/open", json={"path": str(root)}).json()["id"]
    c.base = f"/api/projects/{c.pid}/sections/S1/layer"
    c.root = root
    return c


def test_capabilities_list_the_import_formats(client):
    caps = client.get("/api/server").json()["capabilities"]
    assert set(caps["import_formats"]) == {"explorer_csv", "tissuetie_record", "space_ranger_json"}


def test_a_tissuetie_record_is_imported_measured_and_stores_nothing(client):
    record = client.post(f"/api/projects/{client.pid}/export", json={"kind": "transforms"}).json()
    before = (client.root / "sections" / "S1" / "layer" / "transform.json").read_text()
    r = client.post(f"{client.base}/import", json={"format": "tissuetie_record", "text": json.dumps(record)})
    assert r.status_code == 200
    body = r.json()
    assert np.allclose(body["matrix"], np.asarray(record["matrix"])[:2], atol=1e-6)
    assert body["measurement"]["measured"] is True
    assert (client.root / "sections" / "S1" / "layer" / "transform.json").read_text() == before


def test_an_import_of_the_wrong_kind_is_one_sentence(client):
    bad = client.post(f"{client.base}/import", json={"format": "tissuetie_record", "text": "{}"})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid"
    assert bad.json()["error"]["message"].count(".") <= 2
    assert client.post(f"{client.base}/import", json={"format": "nope", "text": ""}).status_code == 400
    assert client.post(f"{client.base}/import", json={"format": "space_ranger_json", "text": "{}"}).status_code == 400


def test_an_explorer_csv_is_read_in_the_direction_the_writer_wrote_it(client):
    record = client.post(f"/api/projects/{client.pid}/export", json={"kind": "transforms"}).json()
    entry = read_project(client.root)["pairs"][0]
    fixed = 2.0
    m = explorer_matrix(record, entry["he_um_per_px"], fixed)
    text = "\n".join(",".join(repr(float(v)) for v in row) for row in m)
    r = client.post(f"{client.base}/import", json={"format": "explorer_csv", "text": text})
    if r.status_code == 400 and "pixel size" in r.json()["error"]["message"]:
        pytest.skip("the synthetic pair has no fixed-image pixel size")
    assert r.status_code == 200
    assert np.allclose(r.json()["matrix"], np.asarray(record["matrix"])[:2], atol=1e-4)
    assert client.post(f"{client.base}/import", json={"format": "explorer_csv", "text": "1,2\n3,4"}).status_code == 400


def test_export_of_a_pending_pair_is_a_conflict(client):
    p = client.root / "sections" / "S1" / "layer" / "transform.json"
    doc = json.loads(p.read_text())
    doc["tier"], doc["residual_um"] = "pending", None
    doc["reasons"] = [{"code": "not_measured", "text": "x"}]
    p.write_text(json.dumps(doc))
    r = client.post(f"/api/projects/{client.pid}/export", json={"kind": "transforms",
                                                                "items": [{"section": "S1", "layer": "layer"}]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "conflict"
    assert "S1" in r.json()["error"]["message"]
    r = client.post(f"/api/projects/{client.pid}/export", json={"kind": "transforms"})
    assert r.status_code == 409


def test_unknown_routes_and_bad_bodies_answer_with_the_error_shape(client, tmp_path):
    r = client.get("/api/nothing")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    r = client.post("/api/projects/inspect", json={"molecular": "x"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid"
    blocker = tmp_path / "file"
    blocker.write_text("x")
    r = client.post("/api/projects", json={"name": "n", "folder": str(blocker / "sub"),
                                           "sections": [{"tissue_image": "a.tif", "molecular": ["b"]}]})
    assert r.status_code == 400 and "cannot be made" in r.json()["error"]["message"]


def test_the_warp_setting_exists_and_changes_what_a_proposal_may_use(client, tmp_path):
    from tissuetie.serve import jobs

    g = client.get("/api/settings").json()
    assert "methods.allow_warp" in g["values"] and any(f["key"] == "methods.allow_warp" for f in g["fields"])
    assert jobs.settings_for(client.root)[1] is True
    client.put("/api/settings", json={"project": client.pid, "values": {"methods.allow_warp": False}})
    assert jobs.settings_for(client.root)[1] is False
