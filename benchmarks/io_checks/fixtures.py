import json
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

ROOT = Path("<benchmark_archive>/sets")
for name in ("breast_rep1", "breast_5k"):
    t = pq.ParquetFile(ROOT / name / "cells.parquet")
    head = t.read_row_group(0).to_pandas().iloc[:6]
    print(name, "columns", list(head.columns))
    print(head[["cell_id", "x_centroid", "y_centroid"]].to_string(index=False))
    exp = json.loads((ROOT / name / "experiment.xenium").read_text())
    print({k: exp[k] for k in ("analysis_sw_version", "pixel_size", "run_name") if k in exp}, list(exp.keys()))
