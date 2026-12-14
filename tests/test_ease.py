import json
import re
import sys
from pathlib import Path

import pytest

from tissuetie import audit, cli
from tissuetie.cli import main
from tissuetie.hints import checkout, install_hint
from tissuetie.propose import elastic

ARGS = ["align", "m", "--image", "slide.ome.tiff"]
DOC = {"section": "slide", "layer": "layer", "tier": "tissue_verified", "residual_um": 1.0, "status": "verified", "reasons": [],
       "limits": {"nucleus_um": 3, "tissue_um": 28, "region_um": 100}}


@pytest.fixture
def aligned(monkeypatch):
    seen = {}

    def align(out, **kwargs):
        seen.update(out=out, by=audit.user_name(), kwargs=kwargs)
        return DOC

    monkeypatch.setattr(cli, "align_pair", align)
    return seen


def test_the_hint_names_the_checkout_when_the_package_runs_from_one(tmp_path, monkeypatch):
    from tissuetie import hints

    (tmp_path / "src" / "tissuetie").mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'tissuetie'\n")
    monkeypatch.setattr(hints, "__file__", str(tmp_path / "src" / "tissuetie" / "hints.py"))
    root = checkout()
    assert root == tmp_path.resolve()
    hint = install_hint("app")
    assert 'pip install -e ".[app]"' in hint and str(root) in hint and "tissuetie[app]" not in hint


def test_a_folder_without_the_package_source_is_not_a_checkout(tmp_path, monkeypatch):
    from tissuetie import hints

    (tmp_path / "site-packages" / "tissuetie").mkdir(parents=True)
    monkeypatch.setattr(hints, "__file__", str(tmp_path / "site-packages" / "tissuetie" / "hints.py"))
    assert checkout() is None


def test_the_hint_names_the_published_package_outside_a_checkout(monkeypatch):
    monkeypatch.setattr("tissuetie.hints.checkout", lambda: None)
    assert install_hint("elastic") == 'pip install "tissuetie[elastic]"'


def test_no_message_in_the_package_points_at_the_old_quoted_install_line():
    src = Path(__file__).resolve().parents[1] / "src" / "tissuetie"
    stale = [str(p.relative_to(src)) for p in src.rglob("*.py") if "pip install 'tissuetie[" in p.read_text()]
    assert stale == []


def test_serve_without_the_app_extra_gives_the_checkout_install_line(capsys, monkeypatch):
    monkeypatch.setitem(sys.modules, "fastapi", None)
    assert main(["serve", "--no-browser"]) == 2
    err = capsys.readouterr().err
    assert "app extra" in err and install_hint("app") in err


def test_serve_of_a_folder_that_is_not_a_project_is_an_ordinary_mistake(tmp_path, capsys):
    missing = tmp_path / "nowhere"
    assert main(["serve", str(missing), "--no-browser"]) == 2
    err = capsys.readouterr().err
    assert "failed unexpectedly" not in err
    assert f"{missing} holds no project.json. Run `tissuetie align` first" in " ".join(err.split())


def test_serve_says_what_export_says_about_a_folder_without_a_project(tmp_path, capsys):
    folder = tmp_path / "empty"
    folder.mkdir()
    assert main(["export", str(folder), "--kind", "summary"]) == 2
    said = capsys.readouterr().err
    assert main(["serve", str(folder), "--no-browser"]) == 2
    assert capsys.readouterr().err == said


def test_elastic_without_the_extra_is_refused_before_any_work(aligned, capsys, monkeypatch):
    monkeypatch.setattr(elastic, "available", lambda: False)
    assert main([*ARGS, "--out", "o", "--elastic"]) == 2
    err = " ".join(capsys.readouterr().err.split())
    assert aligned == {} and "non-rigid refinement" in err and "elastic extra" in err and install_hint("elastic") in err


def test_elastic_with_the_extra_goes_on(aligned, monkeypatch):
    monkeypatch.setattr(elastic, "available", lambda: True)
    assert main([*ARGS, "--out", "o", "--elastic"]) == 0
    assert aligned["kwargs"]["elastic"] is True


def test_a_folder_with_other_files_and_no_project_is_refused(aligned, tmp_path, capsys):
    out = tmp_path / "slides"
    out.mkdir()
    (out / "slide.ome.tiff").write_bytes(b"x")
    assert main([*ARGS, "--out", str(out)]) == 2
    err = " ".join(capsys.readouterr().err.split())
    assert aligned == {}
    assert f"{out} is not empty and holds no TissueTie project. Give a new or empty folder, or the folder of an existing project." in err


def test_a_new_an_empty_and_an_existing_project_folder_are_accepted(aligned, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / ".DS_Store").write_bytes(b"x")
    project = tmp_path / "project"
    project.mkdir()
    (project / "project.json").write_text(json.dumps({"pairs": []}))
    (project / "other.txt").write_text("x")
    for out in (tmp_path / "new", empty, project):
        assert main([*ARGS, "--out", str(out)]) == 0


def test_aligning_a_section_again_says_the_old_result_is_kept(aligned, tmp_path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    (project / "project.json").write_text(json.dumps({"pairs": [{"section": "slide", "layer": "layer"}]}))
    assert main([*ARGS, "--out", str(project)]) == 0
    assert "section slide is already in this project: aligned again; the previous result is kept in the history." in capsys.readouterr().err
    assert main(["align", "m", "--image", "slide.ome.tiff", "--out", str(project), "--section", "other"]) == 0
    assert "already in this project" not in capsys.readouterr().err
    assert main([*ARGS, "--out", str(tmp_path / "fresh")]) == 0
    assert "already in this project" not in capsys.readouterr().err


def test_by_replaces_the_operating_system_user_name(aligned, monkeypatch):
    monkeypatch.setenv("USER", "os-login")
    assert main([*ARGS, "--out", "o"]) == 0
    assert aligned["by"] == "os-login"
    assert main([*ARGS, "--out", "o", "--by", "Reviewer A"]) == 0
    assert aligned["by"] == "Reviewer A"
    assert main([*ARGS, "--out", "o"]) == 0
    assert aligned["by"] == "os-login"


def test_by_is_what_the_run_record_and_the_history_hold(monkeypatch):
    monkeypatch.setenv("USER", "os-login")
    audit.set_by("Reviewer A")
    try:
        run = audit.run_record(seed=0, settings={}, threads={}, hash_mode="auto", hash_limit_gb=2.0)
    finally:
        audit.set_by(None)
    assert run["by"] == "Reviewer A" and audit.user_name() == "os-login"


def test_the_all_extra_is_the_union_of_the_others_and_the_license_is_an_spdx_string():
    import tomllib

    root = Path(__file__).resolve().parents[1]
    meta = tomllib.loads((root / "pyproject.toml").read_text())
    extras = meta["project"]["optional-dependencies"]
    assert sorted(extras["all"]) == sorted({d for k, v in extras.items() if k not in ("all", "test") for d in v})
    assert meta["project"]["license"] == "BSD-3-Clause"
    assert not [c for c in meta["project"]["classifiers"] if c.startswith("License ::")]
    assert any(r.replace(" ", "").startswith("setuptools>=77") for r in meta["build-system"]["requires"])



def test_the_command_line_can_confirm_a_pixel_size_and_by_default_does_not(aligned):
    assert main([*ARGS, "--out", "o"]) == 0
    assert aligned["kwargs"]["pixel_size_confirmed"] is False
    assert main([*ARGS, "--out", "p", "--pixel-size-confirmed"]) == 0
    assert aligned["kwargs"]["pixel_size_confirmed"] is True


def test_the_previous_inputs_are_read_from_the_revision_the_manifest_names(tmp_path):
    import json

    from tissuetie.workflow import _previous_inputs

    folder = tmp_path / "sections" / "S" / "layer"
    (folder / "revisions" / "r2").mkdir(parents=True)
    (folder / "transform.json").write_text(json.dumps({"audit": {"inputs": ["plain"]}}))
    (folder / "revisions" / "r2" / "transform.json").write_text(json.dumps({"audit": {"inputs": ["revision"]}}))
    (folder / "revisions" / "r2" / "measurement.json").write_text("{}")
    assert _previous_inputs(tmp_path, "S", "layer") == ["plain"]
    (folder / "revision.json").write_text(json.dumps({"revision": "r2"}))
    assert _previous_inputs(tmp_path, "S", "layer") == ["revision"]
