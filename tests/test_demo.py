import json
import shutil
import time

import pandas as pd
import pytest

from tissuetie import demo
from tissuetie.cli import main


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sample") / "demo"
    started = time.perf_counter()
    assert main(["demo", str(folder)]) == 0
    return {"folder": folder, "seconds": time.perf_counter() - started}


def written(folder) -> float:
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) / 1e6


def test_the_sample_is_small_and_quick(sample):
    assert written(sample["folder"]) < 20.0 and sample["seconds"] < 15.0


def test_the_sample_holds_a_slide_with_its_pixel_size_cells_with_nuclei_and_a_space_ranger_folder(sample):
    import tifffile

    folder = sample["folder"]
    with tifffile.TiffFile(folder / demo.SLIDE) as tif:
        assert "PhysicalSizeX" in tif.ome_metadata
    cells = pd.read_csv(folder / demo.CELLS / "cells.csv")
    nuclei = pd.read_csv(folder / demo.CELLS / "nucleus_boundaries.csv")
    assert {"cell_id", "x_centroid", "y_centroid"} <= set(cells.columns) and {"cell_id", "vertex_x", "vertex_y"} <= set(nuclei.columns)
    assert set(nuclei["cell_id"]) == set(cells["cell_id"])
    spatial = folder / demo.SPOTS / "spatial"
    assert (spatial / "tissue_hires_image.png").is_file() and (spatial / "tissue_positions.csv").is_file()
    assert {"tissue_hires_scalef", "spot_diameter_fullres"} <= set(json.loads((spatial / "scalefactors_json.json").read_text()))


def test_the_demo_prints_the_commands_to_run_next(sample, tmp_path, capsys):
    assert main(["demo", str(tmp_path / "again")]) == 0
    out = capsys.readouterr().out
    folder = tmp_path / "again"
    assert f"tissuetie align {folder / 'cells'} --image {folder / 'slide.ome.tiff'} --out {folder / 'project'} --section cells" in out
    assert f"tissuetie align {folder / 'visium'} --image {folder / 'slide.ome.tiff'} --out {folder / 'project'} --section spots" in out
    assert f"tissuetie serve {folder / 'project'}" in out


def test_the_demo_refuses_a_folder_that_is_not_empty(tmp_path, capsys):
    (tmp_path / "keep.txt").write_text("mine")
    assert main(["demo", str(tmp_path)]) == 2
    assert "is not empty" in capsys.readouterr().err
    assert [p.name for p in tmp_path.iterdir()] == ["keep.txt"]


def test_the_demo_accepts_an_empty_folder_that_exists(tmp_path):
    assert main(["demo", str(tmp_path)]) == 0 and (tmp_path / demo.SLIDE).is_file()


def align(sample, capsys, *parts, out="project"):
    folder = sample["folder"]
    code = main(["align", *parts, "--image", str(folder / demo.SLIDE), "--out", str(folder / out)])
    return code, capsys.readouterr()


def test_the_cell_example_reaches_the_nucleus_tier_and_has_nothing_left_to_do(sample, capsys):
    code, said = align(sample, capsys, str(sample["folder"] / demo.CELLS), "--section", "cells", "--by", "Test Person")
    assert code == 0
    assert said.out.splitlines()[0].startswith("cells/layer: nucleus_verified,") and "Next:" not in said.out
    folder = sample["folder"] / "project"
    record = json.loads((folder / "sections" / "cells" / "layer" / "transform.json").read_text())
    assert record["tier"] == "nucleus_verified" and record["history"][0]["by"] == "Test Person"
    assert json.loads((folder / "project.json").read_text())["audit"]["runs"][0]["by"] == "Test Person"


def test_the_spot_example_reaches_the_tissue_tier(sample, capsys):
    code, said = align(sample, capsys, str(sample["folder"] / demo.SPOTS), "--section", "spots")
    assert code == 0 and said.out.splitlines()[0].startswith("spots/layer: tissue_verified,") and "Next:" not in said.out
    summary = main(["export", str(sample["folder"] / "project"), "--kind", "summary"])
    assert summary == 0
    table = pd.read_csv(sample["folder"] / "project" / "exports" / "summary.tsv", sep="\t")
    assert set(table["tier"]) == {"nucleus_verified", "tissue_verified"} and table["next_steps"].isna().all()


def test_the_cell_table_alone_is_verified_at_tissue_level_and_the_next_line_says_how_to_run_the_nucleus_test(sample, capsys, tmp_path):
    shutil.copy(sample["folder"] / demo.CELLS / "cells.csv", tmp_path / "cells.csv")
    code, said = align(sample, capsys, str(tmp_path / "cells.csv"), "--section", "plain", out="plain")
    lines = said.out.splitlines()
    assert code == 0 and lines[0].startswith("plain/layer: tissue_verified,")
    [next_line] = [line for line in lines if line.startswith("Next: ")]
    assert "nucleus_boundaries" in next_line and "vertex_x" in next_line
    shutil.copy(sample["folder"] / demo.CELLS / "nucleus_boundaries.csv", tmp_path / "nucleus_boundaries.csv")
    code, said = align(sample, capsys, str(tmp_path / "cells.csv"), "--section", "plain", out="plain2")
    assert said.out.splitlines()[0].startswith("plain/layer: nucleus_verified,") and "Next:" not in said.out


def test_the_spot_folder_without_its_image_says_so_and_what_to_do(sample, capsys, tmp_path):
    shutil.copytree(sample["folder"] / demo.SPOTS, tmp_path / "bare")
    (tmp_path / "bare" / "spatial" / "tissue_hires_image.png").unlink()
    code, said = align(sample, capsys, str(tmp_path / "bare"), "--section", "bare", out="bare")
    lines = [line for line in said.out.splitlines() if line.startswith("Next: ")]
    assert code == 0 and said.out.splitlines()[0].startswith("bare/layer: pending,")
    assert lines[0] == ("Next: No image of the layer's own was found. Give --reference IMAGE, or keep tissue_hires_image.png in the "
                        "folder: without it this layer cannot reach a tier.")
    assert any("tissuetie serve" in line and "--alignment" in line for line in lines[1:])


def test_on_windows_the_printed_commands_quote_a_folder_with_a_space_in_double_quotes(tmp_path, capsys, monkeypatch):
    import argparse
    import types

    from tissuetie import cli

    monkeypatch.setattr(demo, "write_demo", lambda folder: {"megabytes": 1.0, "n_cells": 1, "n_spots": 1})
    monkeypatch.setattr(cli, "sys", types.SimpleNamespace(platform="win32"))
    folder = tmp_path / "my demo"
    assert cli.demo_command(argparse.Namespace(folder=str(folder))) == 0
    out = capsys.readouterr().out
    assert f'tissuetie align "{folder / "cells"}" --image "{folder / "slide.ome.tiff"}" --out "{folder / "project"}" --section cells' in out
    assert f'tissuetie serve "{folder / "project"}"' in out
