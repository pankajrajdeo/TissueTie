import json
import time

import cv2
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from tissuetie.cli import main
from tissuetie.serve.app import COOKIE, create_app
from synthetic_registration import UM, W, make_slide, mirror, render_reference, spot_layer

TOKEN = "t" * 24


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("serve")
    slide = make_slide(tmp)
    true = mirror(W * UM)
    ref, _ = render_reference(slide, true)
    xy = spot_layer(slide, true)
    table = tmp / "spots.csv"
    pd.DataFrame({"x": xy[:, 0], "y": xy[:, 1]}).to_csv(table, index=False)
    cv2.imwrite(str(tmp / "ref.png"), cv2.cvtColor(ref, cv2.COLOR_RGB2BGR))
    out = tmp / "project"
    assert main(["align", str(table), "--image", str(slide["path"]), "--reference", str(tmp / "ref.png"),
                 "--reference-um-per-px", "2.0", "--unit", "spots", "--out", str(out), "--section", "S1"]) == 0
    yield {"tmp": tmp, "out": out, "slide": slide, "table": table, "true": true, "n": len(xy)}
    slide["pyr"].close()


@pytest.fixture()
def client(made, monkeypatch):
    monkeypatch.setenv("TISSUETIE_CONFIG_DIR", str(made["tmp"] / "user"))
    app = create_app(token=TOKEN)
    c = TestClient(app, headers={"x-tissuetie-token": TOKEN})
    pid = c.post("/api/projects/open", json={"path": str(made["out"])}).json()["id"]
    c.pid = pid
    c.base = f"/api/projects/{pid}/sections/S1/layer"
    return c


def test_nothing_answers_without_the_token(made, monkeypatch):
    monkeypatch.setenv("TISSUETIE_CONFIG_DIR", str(made["tmp"] / "user"))
    c = TestClient(create_app(token=TOKEN), follow_redirects=False)
    r = c.get("/api/server")
    assert r.status_code == 403 and r.json()["error"]["code"] == "refused"
    assert c.get("/t/wrong").status_code == 403
    r = c.get(f"/t/{TOKEN}")
    assert r.status_code == 303 and COOKIE in r.headers["set-cookie"] and "HttpOnly" in r.headers["set-cookie"]
    assert c.get("/api/server").json()["name"] == "tissuetie"


def test_other_hosts_and_origins_are_refused(made, monkeypatch):
    monkeypatch.setenv("TISSUETIE_CONFIG_DIR", str(made["tmp"] / "user"))
    c = TestClient(create_app(token=TOKEN, port=8123), headers={"x-tissuetie-token": TOKEN})
    assert c.get("/api/server", headers={"host": "evil.example:8123"}).status_code == 403
    assert c.get("/api/server", headers={"host": "127.0.0.1:8123"}).status_code == 200
    assert c.get("/api/server", headers={"host": "127.0.0.1:8123", "origin": "http://evil.example"}).status_code == 403


def test_queue_and_detail_follow_the_contract(client, made):
    rows = client.get(f"/api/projects/{client.pid}/sections").json()
    assert rows["limits"] == {"nucleus_um": 3, "tissue_um": 28, "region_um": 100}
    row = rows["rows"][0]
    assert row["section"] == "S1" and row["unit"] == "spot" and row["tier"] == "tissue_verified"
    assert row["residual_um"] is not None and row["thumbnail"].endswith("/thumbnail.jpg")
    d = client.get(client.base).json()
    assert d["matrix"] and d["image"]["tile_size"] == 256 and d["correctable"] is True
    assert d["reference"] and d["points"]["count"] == made["n"] and d["points"]["diameter_um"] == 55
    assert d["residual"]["basis"] == "image keypoints" and d["limits"]["region_um"] == 100
    p = client.get(f"/api/projects/{client.pid}").json()
    assert p["counts"]["tissue_verified"] == 1 and sum(p["counts"][k] for k in
                                                       ("nucleus_verified", "tissue_verified", "region_level", "pending")) == p["n_sections"]


def test_tiles_thumbnail_and_points(client, made):
    d = client.get(client.base).json()
    z = d["image"]["levels"] - 1
    r = client.get(f"{client.base}/tiles/tissue/{z}/0/0.jpg")
    assert r.status_code == 200 and r.content[:2] == b"\xff\xd8"
    assert client.get(f"{client.base}/tiles/tissue/{z}/999/0.jpg").status_code == 404
    r = client.get(f"{client.base}/tiles/reference/{z}/0/0.jpg")
    assert r.status_code == 200 and r.content[:2] == b"\xff\xd8"
    t = client.get(f"{client.base}/thumbnail.jpg")
    assert t.status_code == 200
    r = client.get(f"{client.base}/points")
    n = int(r.headers["X-Point-Count"])
    assert n == int(r.headers["X-Point-Total"]) == made["n"] and len(r.content) == n * 10
    x = np.frombuffer(r.content[:4 * n], "<f4")
    shifted = np.frombuffer(client.get(f"{client.base}/points", params={"m": "1,0,10,0,1,0"}).content[:4 * n], "<f4")
    assert np.allclose(shifted - x, 10, atol=1e-3)
    assert client.get(f"{client.base}/points", params={"m": "1,2"}).status_code == 400


def test_preview_measures_and_writes_nothing(client, made):
    before = (made["out"] / "sections" / "S1" / "layer" / "transform.json").read_text()
    r = client.post(f"{client.base}/preview", json={"correction": {"nudge_um": [400, 0]}})
    assert r.status_code == 200
    m = r.json()
    assert m["current"]["tier"] == "tissue_verified"
    assert m["tier"] != "tissue_verified" or m["residual_um"] > client.get(client.base).json()["residual"]["unseen_um"]
    assert (made["out"] / "sections" / "S1" / "layer" / "transform.json").read_text() == before
    bad = client.post(f"{client.base}/preview", json={"correction": {"landmarks": [[0, 0, 0, 0]]}})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid"


def test_an_identity_correction_previews_the_stored_number(client, made):
    stored = json.loads((made["out"] / "sections" / "S1" / "layer" / "transform.json").read_text())["residual_um"]
    r = client.post(f"{client.base}/preview", json={"correction": {"nudge_um": [0, 0]}})
    assert r.status_code == 200 and r.json()["residual_um"] == stored


def test_the_detail_carries_the_quality_block_and_the_per_window_error_map(client, made):
    d = client.get(client.base).json()
    q = d["quality"]
    assert q["orientation"]["mirrored"] is True and q["pixel_size"]["implied_um_per_px"] > 0
    assert q["covered_share"] is not None and q["registration_error"]["p90_um"] is not None
    assert d["has_residual_map"] and d["residual_map"].endswith("/residual_map")
    m = client.get(client.base + "/residual_map").json()
    assert m["window_um"] == 160 and m["windows"]
    w = m["windows"][0]
    assert {"x", "y", "size_um", "state", "n", "offset_um", "length_um", "report"} <= set(w)
    assert "median_um" not in w and "held_out" not in w
    assert any(x["report"] for x in m["windows"]) and all(x["state"] == "measured" for x in m["windows"])
    assert client.get("/api/server").json()["capabilities"]["residual_map"] is True


def test_save_decision_and_export(client, made):
    r = client.post(f"{client.base}/save", json={"correction": {"nudge_um": [0, 0]}})
    assert r.status_code == 200
    row = r.json()["row"]
    assert row["source"] == "manual" and r.json()["measurement"]["measured"] is True
    doc = json.loads((made["out"] / "sections" / "S1" / "layer" / "transform.json").read_text())
    assert doc["saved"]["by"] and doc["source"] == "manual"
    dec = client.post(f"{client.base}/decision", json={"decision": "accepted", "note": "looks right"})
    assert dec.json()["row"]["status"] == "accepted" and dec.json()["row"]["tier"] == row["tier"]
    assert client.post(f"{client.base}/decision", json={"decision": "maybe"}).status_code == 400
    e = client.post(f"/api/projects/{client.pid}/export", json={"kind": "transforms"})
    assert e.status_code == 200 and "attachment" in e.headers["content-disposition"]
    exported = e.json()
    assert exported["limits"]["tissue_um"] == 28 and exported["measurement_kind"] and exported["tissuetie_version"]
    s = client.post(f"/api/projects/{client.pid}/export", json={"kind": "summary", "format": "csv"})
    assert s.text.splitlines()[0].startswith("project,section,layer")
    assert client.post(f"/api/projects/{client.pid}/export", json={"kind": "explorer_csv"}).status_code == 400


def test_propose_runs_as_a_job(client, made):
    r = client.post(f"/api/projects/{client.pid}/propose", json={"items": [{"section": "S1", "layer": "layer"}]})
    assert r.status_code == 200
    jid = r.json()["id"]
    for _ in range(300):
        job = client.get(f"/api/jobs/{jid}").json()
        if job["state"] in ("done", "failed", "cancelled"):
            break
        time.sleep(0.5)
    assert job["state"] == "done", job
    assert client.get(client.base).json()["source"] != "manual"
    assert client.get(f"/api/projects/{client.pid}/jobs").json()["jobs"][0]["id"] == jid
    assert client.post(f"/api/projects/{client.pid}/propose", json={"items": []}).status_code == 400
    assert client.get("/api/jobs/nope").status_code == 404


def test_settings_are_shared_with_the_command_line(client, made):
    r = client.get("/api/settings", params={"project": client.pid}).json()
    assert r["scope"] == "project" and r["values"]["limits.tissue_um"] == 28 and r["fields"]
    assert any(c["id"] == "elastix" for c in r["available"]["components"])
    r = client.put("/api/settings", json={"project": client.pid, "values": {"limits.tissue_um": 40}}).json()
    assert r["values"]["limits.tissue_um"] == 40
    assert (made["out"] / "tissuetie.toml").is_file()
    assert client.get(f"/api/projects/{client.pid}/sections").json()["limits"]["tissue_um"] == 40
    bad = client.put("/api/settings", json={"project": client.pid, "values": {"limits.tissue_um": -1, "nope": 1}})
    assert bad.status_code == 400 and set(bad.json()["error"]["fields"]) == {"limits.tissue_um", "nope"}
    r = client.post("/api/settings/reset", json={"project": client.pid}).json()
    assert r["values"]["limits.tissue_um"] == 28 and not (made["out"] / "tissuetie.toml").exists()


def test_inspect_and_files(client, made):
    ok = client.post("/api/projects/inspect", json={"tissue_image": str(made["slide"]["path"]), "molecular": [str(made["table"])]}).json()
    assert ok["ready"] is True and ok["unit"] in ("spot", "cell") and ok["tissue_um_per_px"]["value"] > 0
    bad = client.post("/api/projects/inspect", json={"tissue_image": str(made["tmp"] / "none.tif"), "molecular": ["/nonexistent"]})
    assert bad.status_code == 200 and bad.json()["ready"] is False and len(bad.json()["problems"]) == 2
    listing = client.get("/api/files", params={"path": str(made["tmp"])}).json()
    assert {e["name"] for e in listing["entries"]} >= {"project", "spots.csv"}
    assert client.get("/api/files", params={"path": str(made["tmp"] / "none")}).status_code == 404
    assert client.post("/api/projects/open", json={"path": str(made["tmp"])}).status_code == 400


def test_images_are_withheld_when_the_terms_forbid_them(client, made):
    path = made["out"] / "project.json"
    doc = json.loads(path.read_text())
    doc["display_images"] = False
    path.write_text(json.dumps(doc))
    try:
        r = client.get(f"{client.base}/tiles/tissue/0/0/0.jpg")
        assert r.status_code == 403 and r.json()["error"]["code"] == "not_displayable"
        assert client.get(f"{client.base}/thumbnail.jpg").status_code == 403
        assert client.get(f"/api/projects/{client.pid}/sections").json()["rows"][0]["thumbnail"] is None
    finally:
        doc["display_images"] = True
        path.write_text(json.dumps(doc))


def test_a_new_project_is_aligned_in_a_job(client, made):
    folder = made["tmp"] / "fresh"
    r = client.post("/api/projects", json={"name": "Fresh", "folder": str(folder), "sections": [
        {"name": "A", "tissue_image": str(made["slide"]["path"]), "molecular": [str(made["table"])]}]})
    assert r.status_code == 200, r.text
    jid = r.json()["job"]["id"]
    for _ in range(300):
        job = client.get(f"/api/jobs/{jid}").json()
        if job["state"] in ("done", "failed", "cancelled"):
            break
        time.sleep(0.5)
    assert job["state"] == "done", job
    p = client.get(f"/api/projects/{r.json()['project']['id']}").json()
    assert p["name"] == "Fresh" and p["n_sections"] == 1
    assert client.post("/api/projects", json={"name": "Fresh", "folder": str(folder), "sections": [{}]}).status_code == 409
