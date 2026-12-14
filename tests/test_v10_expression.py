import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

h5py = pytest.importorskip("h5py")

MODULES = Path(__file__).resolve().parents[1] / "benchmarks" / "validation"
sys.path.insert(0, str(MODULES))

import v10_section as V  # noqa: E402

pytestmark = pytest.mark.skipif(not MODULES.is_dir(), reason="the benchmark scripts are not part of this copy")


def write_matrix(path):
    data = np.array([3, 1, 2, 5], dtype=np.int32)
    indices = np.array([0, 1, 1, 2], dtype=np.int64)
    indptr = np.array([0, 2, 3, 4], dtype=np.int64)
    with h5py.File(path, "w") as h:
        m = h.create_group("matrix")
        m["barcodes"] = np.array([b"c1", b"c2", b"c3"])
        m["data"], m["indices"], m["indptr"] = data, indices, indptr
        m["shape"] = np.array([3, 3], dtype=np.int32)
        f = m.create_group("features")
        f["name"] = np.array([b"A", b"B", b"NegControl"])
        f["feature_type"] = np.array([b"Gene Expression", b"Gene Expression", b"Negative Control Probe"])


def test_a_loose_matrix_file_is_read_and_left_in_place(tmp_path):
    held = tmp_path / "held" / "s"
    held.mkdir(parents=True)
    pd.DataFrame({"cell_id": ["c1", "c2", "c3"], "x_centroid": [0.0, 1.0, 2.0], "y_centroid": [0.0, 1.0, 2.0]}).to_parquet(held / "cells.parquet")
    h5 = tmp_path / "cell_feature_matrix.h5"
    write_matrix(h5)
    cells, X, col, total, names, missing, n_bar = V.load_targets("s", str(h5), str(tmp_path / "work"), held=str(tmp_path / "held"))
    assert h5.exists()
    assert list(names) == ["A", "B"]
    assert X.shape == (2, 3) and n_bar == 3 and missing == 0
    assert list(total) == [4.0, 2.0, 0.0]
