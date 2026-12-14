import json
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

import tissuetie as tt
from tissuetie.project import ProjectError
from synthetic_registration import UM, W, make_slide, mirror, spot_layer


@pytest.fixture(scope="module")
def slide(tmp_path_factory):
    s = make_slide(tmp_path_factory.mktemp("api"))
    yield s
    s["pyr"].close()


def test_the_stable_names_are_there_and_importing_the_package_loads_none_of_the_heavy_modules():
    code = ("import sys, tissuetie; assert not any(m in sys.modules for m in ('cv2', 'tissuetie.workflow', 'tissuetie.project')); "
            "print(' '.join(tissuetie.__all__))")
    names = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.split()
    assert {"align_section", "check_section", "read_record", "apply_transform", "read_project"} <= set(names)
    with pytest.raises(AttributeError, match="no attribute"):
        tt.not_a_name


def test_align_one_section_read_its_record_and_move_points_without_the_command_line(slide, tmp_path):
    xy = spot_layer(slide, mirror(W * UM))
    table = tmp_path / "s.csv"
    pd.DataFrame({"x": xy[:, 0], "y": xy[:, 1]}).to_csv(table, index=False)
    doc = tt.align_section(tmp_path / "p", molecular=table, image=slide["path"], section="S", unit="spots", log=lambda m: None)
    record = tt.read_record(tmp_path / "p", "S")
    assert record["tier"] in ("tissue_verified", "nucleus_verified", "region_level", "pending")
    assert record["measured_tier"] == doc["tier"] and record["section"] == "S"
    moved = tt.apply_transform(record, xy)
    assert moved.shape == xy.shape and np.isfinite(moved).all()
    assert np.allclose(moved, tt.apply_transform(doc, xy))
    assert [p["section"] for p in tt.read_project(tmp_path / "p")["pairs"]] == ["S"]
    with pytest.raises(ProjectError, match="holds S/layer"):
        tt.read_record(tmp_path / "p", "missing")
