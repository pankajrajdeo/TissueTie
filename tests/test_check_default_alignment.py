import json
from pathlib import Path

import numpy as np
import pytest

from tissuetie import demo
from tissuetie.cli import main
from tissuetie.export import explorer_matrix
from tissuetie.propose import readers

XENIUM_UM = 0.2125
SHIFT = [[1.0, 0.0, -900.0], [0.0, 1.0, -600.0]]


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sample") / "demo"
    demo.write_demo(folder)
    (folder / demo.CELLS / "experiment.xenium").write_text(json.dumps({"pixel_size": XENIUM_UM}), encoding="utf-8")
    return folder


def explorer_csv(path: Path, matrix=SHIFT, he_um=0.5) -> Path:
    readers.write_explorer_matrix(path, explorer_matrix({"matrix": matrix}, he_um, XENIUM_UM))
    return path


def copy_of(sample: Path, tmp_path: Path) -> Path:
    import shutil

    target = tmp_path / "run"
    shutil.copytree(sample, target)
    return target


def check(folder: Path, *extra) -> int:
    return main(["check", *extra, "--molecular", str(folder / demo.CELLS), "--image", str(folder / demo.SLIDE)])


def test_the_one_alignment_csv_in_the_xenium_folder_is_checked_and_named(sample, tmp_path, capsys):
    folder = copy_of(sample, tmp_path)
    csv = explorer_csv(folder / demo.CELLS / "he_imagealignment.csv")
    assert check(folder) == 0
    out, err = capsys.readouterr()
    assert "nucleus_verified" in out and "Explorer alignment he_imagealignment.csv" in out
    named = [line for line in err.splitlines() if "checking the Explorer alignment" in line]
    assert len(named) == 1 and str(csv.resolve()) in named[0] and "Xenium folder" in named[0]


def test_the_one_alignment_csv_beside_the_image_is_checked_when_the_xenium_folder_has_none(sample, tmp_path, capsys):
    folder = copy_of(sample, tmp_path)
    csv = explorer_csv(folder / "slide_imagealignment.csv")
    assert check(folder) == 0
    err = capsys.readouterr().err
    named = [line for line in err.splitlines() if "checking the Explorer alignment" in line]
    assert len(named) == 1 and str(csv.resolve()) in named[0] and "beside the image" in named[0]


def test_the_image_stem_picks_among_several_csvs_beside_the_image(sample, tmp_path, capsys):
    folder = copy_of(sample, tmp_path)
    explorer_csv(folder / "other_imagealignment.csv", matrix=[[1.0, 0.0, 5.0], [0.0, 1.0, 5.0]])
    csv = explorer_csv(folder / "slide.ome_imagealignment.csv")
    assert check(folder) == 0
    assert str(csv.resolve()) in capsys.readouterr().err


def test_no_alignment_csv_is_refused_with_what_was_looked_for_and_the_explicit_command(sample, tmp_path, capsys):
    folder = copy_of(sample, tmp_path)
    assert check(folder) == 2
    err = capsys.readouterr().err
    assert err.startswith("tissuetie: ") and err.count("\n") == 1
    assert "imagealignment.csv" in err and "the Xenium folder" in err and "the image's folder" in err
    assert f"tissuetie check ALIGNMENT.csv --molecular {folder / demo.CELLS} --image {folder / demo.SLIDE}" in err


def test_several_alignment_csvs_are_refused_with_their_names(sample, tmp_path, capsys):
    folder = copy_of(sample, tmp_path)
    for name in ("a_imagealignment.csv", "b_imagealignment.csv"):
        explorer_csv(folder / demo.CELLS / name)
    assert check(folder) == 2
    err = capsys.readouterr().err
    assert "2 Explorer alignment CSVs" in err and "a_imagealignment.csv, b_imagealignment.csv" in err and "Give the one to check" in err


def test_the_xenium_folder_comes_before_the_image_folder(sample, tmp_path, capsys):
    folder = copy_of(sample, tmp_path)
    inside = explorer_csv(folder / demo.CELLS / "he_imagealignment.csv")
    explorer_csv(folder / "slide_imagealignment.csv", matrix=[[1.0, 0.0, 5.0], [0.0, 1.0, 5.0]])
    assert check(folder) == 0
    assert str(inside.resolve()) in capsys.readouterr().err


def test_an_explicit_transform_wins_over_a_csv_that_could_have_been_found(sample, tmp_path, capsys):
    folder = copy_of(sample, tmp_path)
    explorer_csv(folder / demo.CELLS / "he_imagealignment.csv")
    assert check(folder, "1,0,-100,0,1,-100") == 1
    out, err = capsys.readouterr()
    assert "pending" in out and "six numbers given" in out and "checking the Explorer alignment" not in err
    assert check(folder, "1,0,-900,0,1,-600") == 0
    assert "six numbers given" in capsys.readouterr().out


def test_the_alignment_option_names_the_transform_and_may_not_be_given_with_one(sample, tmp_path, capsys):
    folder = copy_of(sample, tmp_path)
    csv = explorer_csv(tmp_path / "elsewhere.csv")
    assert check(folder, "--alignment", str(csv)) == 0
    assert "Explorer alignment elsewhere.csv" in capsys.readouterr().out
    assert check(folder, str(csv), "--alignment", str(csv)) == 2
    assert "given twice" in capsys.readouterr().err


def test_a_molecular_input_that_is_not_a_xenium_folder_needs_a_transform(sample, capsys):
    cells_table = sample / demo.CELLS / "cells.csv"
    assert main(["check", "--molecular", str(cells_table), "--image", str(sample / demo.SLIDE)]) == 2
    err = capsys.readouterr().err
    assert "Xenium output folder" in err and "Give a transform.json" in err
