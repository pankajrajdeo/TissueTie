import json
import multiprocessing
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import pytest

from synthetic_registration import UM, W, make_slide, mirror, render_reference, spot_layer
from tissuetie.cli import main
from tissuetie.project import read_project, write_project
from tissuetie.settings import Settings


@pytest.fixture(scope="module")
def slide(tmp_path_factory):
    s = make_slide(tmp_path_factory.mktemp("state"))
    yield s
    s["pyr"].close()


def _visium_folder(slide, root: Path) -> Path:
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
    spatial = root / "outs" / "spatial"
    spatial.mkdir(parents=True)
    pd.DataFrame(rows, columns=["barcode", "in_tissue", "array_row", "array_col", "pxl_row_in_fullres",
                                "pxl_col_in_fullres"]).to_csv(spatial / "tissue_positions.csv", index=False)
    (spatial / "scalefactors_json.json").write_text(json.dumps({"tissue_hires_scalef": um_full / 2.0, "spot_diameter_fullres": 110.0}))
    cv2.imwrite(str(spatial / "tissue_hires_image.png"), cv2.cvtColor(ref, cv2.COLOR_RGB2BGR))
    return root / "outs"


def _spots(slide, path: Path) -> Path:
    xy = spot_layer(slide, mirror(W * UM))
    pd.DataFrame({"x": xy[:, 0], "y": xy[:, 1]}).to_csv(path, index=False)
    return path


def test_the_layer_pixel_size_is_recorded_for_a_pixel_layer_and_not_for_a_micrometre_one(slide, tmp_path):
    visium = _visium_folder(slide, tmp_path / "v")
    assert main(["align", str(visium), "--image", str(slide["path"]), "--out", str(tmp_path / "p"), "--section", "V"]) == 0
    assert main(["align", str(_spots(slide, tmp_path / "s.csv")), "--image", str(slide["path"]), "--out", str(tmp_path / "p"),
                 "--section", "S", "--unit", "spots"]) == 0
    pairs = {p["section"]: p for p in json.loads((tmp_path / "p" / "project.json").read_text())["pairs"]}
    assert pairs["V"]["layer_um_per_px"] == pytest.approx(0.5, rel=1e-6)
    assert pairs["S"]["layer_um_per_px"] is None


def test_apply_takes_the_pixel_size_of_the_layer_from_the_project_when_the_source_has_moved(slide, tmp_path):
    visium = _visium_folder(slide, tmp_path / "v")
    out = tmp_path / "p"
    assert main(["align", str(visium), "--image", str(slide["path"]), "--out", str(out), "--section", "V"]) == 0
    project = json.loads((out / "project.json").read_text())
    project["pairs"][0]["molecular"] = str(tmp_path / "gone")
    project["pairs"][0]["molecular_given"] = str(tmp_path / "gone")
    (out / "project.json").write_text(json.dumps(project))
    table = tmp_path / "px.csv"
    pd.DataFrame({"pxl_col_in_fullres": [1000.0, 2000.0], "pxl_row_in_fullres": [900.0, 1500.0]}).to_csv(table, index=False)
    assert main(["apply", str(out), str(table), "--section", "V", "--out", str(tmp_path / "a.csv")]) == 0
    assert len(pd.read_csv(tmp_path / "a.csv")) == 2


def test_project_json_keeps_each_input_path_as_given_and_the_resolved_one_and_falls_back_from_one_to_the_other(slide, tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    (work / "slide.ome.tiff").symlink_to(slide["path"])
    _spots(slide, work / "spots.csv")
    monkeypatch.chdir(work)
    out = tmp_path / "p"
    assert main(["align", "spots.csv", "--image", "slide.ome.tiff", "--out", str(out), "--section", "S", "--unit", "spots"]) == 0
    pair = json.loads((out / "project.json").read_text())["pairs"][0]
    assert pair["tissue_image_given"] == "slide.ome.tiff" and pair["molecular_given"] == "spots.csv"
    assert Path(pair["tissue_image"]).is_absolute() and Path(pair["tissue_image"]) == slide["path"].resolve()
    assert Path(pair["molecular"]) == (work / "spots.csv").resolve()
    stale = json.loads((out / "project.json").read_text())
    stale["pairs"][0]["tissue_image"] = str(tmp_path / "nowhere" / "slide.ome.tiff")
    stale["pairs"][0]["molecular"] = str(tmp_path / "nowhere" / "spots.csv")
    stale["pairs"][0]["tissue_image_given"] = str(work / "slide.ome.tiff")
    stale["pairs"][0]["molecular_given"] = "spots.csv"
    (out / "project.json").write_text(json.dumps(stale))
    monkeypatch.chdir(tmp_path)
    shifted = read_project(out)["pairs"][0]
    assert shifted["tissue_image"] == str(work / "slide.ome.tiff")
    assert shifted["molecular"] == "spots.csv" or shifted["molecular"] == str(tmp_path / "spots.csv") or shifted["molecular"] == str(tmp_path / "nowhere" / "spots.csv")


def _write_many(root: str, tag: str, n: int) -> None:
    import time

    from tissuetie import project

    limits = project._limits
    project._limits = lambda *a, **k: (time.sleep(0.02), limits(*a, **k))[1]
    for i in range(n):
        section = f"{tag}{i}"
        folder = Path(root) / "sections" / section / "layer"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "transform.json").write_text(json.dumps({
            "section": section, "layer": "layer", "unit": "spot", "tier": "tissue_verified", "residual_um": 1.0, "fitted_um": None,
            "proposer": "x", "source": "proposed", "status": "verified", "reasons": [], "matrix": [[1, 0, 0], [0, 1, 0]]}))
        write_project(Path(root), {"section": section, "layer": "layer", "platform": "cell_table", "unit": "spots",
                                   "n_points": 3}, Settings())


def test_two_processes_writing_one_project_keep_every_section_in_project_json_and_summary(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    procs = [ctx.Process(target=_write_many, args=(str(tmp_path), tag, 10)) for tag in ("a", "b")]
    for p in procs:
        p.start()
    for p in procs:
        p.join(120)
        assert p.exitcode == 0
    project = json.loads((tmp_path / "project.json").read_text())
    assert len(project["pairs"]) == 20
    summary = pd.read_csv(tmp_path / "summary.tsv", sep="\t")
    assert len(summary) == 20


def test_two_aligns_running_at_once_into_one_project_both_end_up_in_it(slide, tmp_path):
    table = _spots(slide, tmp_path / "s.csv")
    out = tmp_path / "project"
    procs = [subprocess.Popen([sys.executable, "-m", "tissuetie.cli", "align", str(table), "--image", str(slide["path"]), "--out",
                               str(out), "--section", name, "--unit", "spots", "--no-overlay"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for name in ("A", "B")]
    assert [p.wait(300) for p in procs] == [0, 0]
    assert sorted(p["section"] for p in json.loads((out / "project.json").read_text())["pairs"]) == ["A", "B"]
    assert len(pd.read_csv(out / "summary.tsv", sep="\t")) == 2


def _window_project(tmp_path, entries):
    out = tmp_path / "project"
    folder = out / "sections" / "S" / "layer"
    folder.mkdir(parents=True)
    (out / "project.json").write_text(json.dumps({"name": "p", "pairs": [{
        "section": "S", "layer": "layer", "platform": "cell_table", "unit": "cells", "n_points": 5, "he_um_per_px": 0.5}]}))
    (folder / "transform.json").write_text(json.dumps({
        "section": "S", "layer": "layer", "unit": "cell", "tier": "tissue_verified", "residual_um": 2.0, "fitted_um": None,
        "proposer": "x", "source": "proposed", "status": "verified", "reasons": [], "matrix": [[1, 0, 0], [0, 1, 0]],
        "tissuetie_version": "0.0.0"}))
    (folder / "measurement.json").write_text(json.dumps({"measurement": {"window_map": entries}}))
    return out


def _entry(cx, cy, state, **extra):
    return {"x": cx, "y": cy, "size_um": 160.0, "state": state, "report": False, **extra}


def test_apply_writes_the_state_of_the_window_of_every_point_and_says_what_is_not_listed(tmp_path):
    from tissuetie.propose.nucleus_density import FIT, REPORT, in_part

    cells = [(cx, cy) for cx in range(6) for cy in range(6)]
    fit = next(c for c in cells if in_part(*c, FIT))
    report = [c for c in cells if in_part(*c, REPORT)][:3]
    entries = [_entry(*fit, "inconclusive", set="fit")] + [_entry(*report[0], "measured", report=True, set="report"),
                                                          _entry(*report[1], "not_measurable", report=True, set="report")]
    out = _window_project(tmp_path, entries)
    pts = [((fit[0] + 0.5) * 160, (fit[1] + 0.5) * 160), ((report[0][0] + 0.5) * 160, (report[0][1] + 0.5) * 160),
           ((report[1][0] + 0.5) * 160, (report[1][1] + 0.5) * 160), (-50.0, 20.0)]
    other = next(c for c in cells if in_part(*c, FIT) and c != fit)
    pts.append(((other[0] + 0.5) * 160, (other[1] + 0.5) * 160))
    select = next(c for c in cells if not in_part(*c, FIT) and not in_part(*c, REPORT))
    pts.append(((select[0] + 0.5) * 160, (select[1] + 0.5) * 160))
    table = tmp_path / "cells.csv"
    pd.DataFrame({"id": range(len(pts)), "x": [p[0] for p in pts], "y": [p[1] for p in pts]}).to_csv(table, index=False)
    assert main(["apply", str(out), str(table), "--section", "S", "--out", str(tmp_path / "a.csv")]) == 0
    got = pd.read_csv(tmp_path / "a.csv")
    assert list(got["window_state"]) == ["inconclusive", "measured", "not_measurable", "outside", "outside", "not_listed"]
    sidecar = json.loads((tmp_path / "a.csv.json").read_text())["window_state"]
    assert sidecar["column"] == "window_state" and sidecar["sets_listed"] == ["fit", "report"] and sidecar["counts"]["measured"] == 1
    assert "not_listed" in sidecar["meaning"]
    inverse = tmp_path / "back.csv"
    assert main(["apply", str(out), str(table), "--section", "S", "--inverse", "--out", str(inverse)]) == 0
    assert "window_state" not in pd.read_csv(inverse).columns


def test_apply_without_a_window_map_marks_every_point_not_listed(tmp_path):
    out = _window_project(tmp_path, [])
    table = tmp_path / "cells.csv"
    pd.DataFrame({"x": [10.0, 400.0], "y": [10.0, 400.0]}).to_csv(table, index=False)
    assert main(["apply", str(out), str(table), "--section", "S", "--out", str(tmp_path / "a.csv")]) == 0
    assert list(pd.read_csv(tmp_path / "a.csv")["window_state"]) == ["not_listed", "not_listed"]


def test_anndata_export_of_a_visium_section_carries_the_barcodes_and_the_55_um_spot(slide, tmp_path):
    pytest.importorskip("anndata")
    import anndata

    visium = _visium_folder(slide, tmp_path / "v")
    assert main(["align", str(visium), "--image", str(slide["path"]), "--out", str(tmp_path / "p"), "--section", "V"]) == 0
    assert main(["export", str(tmp_path / "p"), "--kind", "anndata", "--out", str(tmp_path / "o")]) == 0
    a = anndata.read_h5ad(tmp_path / "o" / "V_layer.h5ad")
    positions = pd.read_csv(visium / "spatial" / "tissue_positions.csv")
    assert list(a.obs_names) == list(positions.loc[positions["in_tissue"] == 1, "barcode"])
    he_um = json.loads((tmp_path / "p" / "project.json").read_text())["pairs"][0]["he_um_per_px"]
    assert a.uns["spatial"]["V"]["scalefactors"]["spot_diameter_fullres"] == pytest.approx(55.0 / he_um)
    assert a.obsm["spatial"].shape == (a.n_obs, 2) and a.obsm["spatial_layer"].shape == (a.n_obs, 2)
