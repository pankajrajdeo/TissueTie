from pathlib import Path

import numpy as np
import pandas as pd

BOUNDARY_FILES = ("nucleus_boundaries.parquet", "nucleus_boundaries.csv.gz", "nucleus_boundaries.csv")
ID_COLUMNS = ("cell_id", "label_id")
VERTEX_COLUMNS = ("vertex_x", "vertex_y")
MIN_SHARE = 0.5


def centroids(frame: pd.DataFrame) -> np.ndarray | None:
    keys = [c for c in ID_COLUMNS if c in frame.columns]
    if not keys or not set(VERTEX_COLUMNS) <= set(frame.columns):
        return None
    ok = frame[keys].notna().all(axis=1).to_numpy()
    frame = frame.loc[ok]
    inverse, groups = pd.factorize(pd.MultiIndex.from_frame(frame[keys]) if len(keys) > 1 else frame[keys[0]], sort=True)
    x, y = frame[VERTEX_COLUMNS[0]].to_numpy(float), frame[VERTEX_COLUMNS[1]].to_numpy(float)
    order = np.argsort(inverse, kind="stable")
    x, y, inverse = x[order], y[order], inverse[order]
    n = np.bincount(inverse, minlength=len(groups))
    first = np.r_[0, np.cumsum(n)[:-1]]
    last = first + n - 1
    follow = np.arange(len(x)) + 1
    follow[last] = first
    cross = x * y[follow] - x[follow] * y
    area = np.bincount(inverse, weights=cross, minlength=len(groups)) / 2
    cx = np.bincount(inverse, weights=(x + x[follow]) * cross, minlength=len(groups))
    cy = np.bincount(inverse, weights=(y + y[follow]) * cross, minlength=len(groups))
    mean = np.c_[np.bincount(inverse, weights=x, minlength=len(groups)), np.bincount(inverse, weights=y, minlength=len(groups))] / n[:, None]
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where((np.abs(area) > 1e-9)[:, None], np.c_[cx, cy] / (6 * area)[:, None], mean)
    return out[np.isfinite(out).all(axis=1)]


def read_beside(sources, n_cells: int) -> tuple[np.ndarray | None, str | None]:
    """Nucleus centroids in micrometres from the polygon file that sits next to a cell table, and the file's name; nothing
    when there is none, it cannot be read, or it holds fewer than MIN_SHARE of the cells' count."""
    for source in (s for s in sources or [] if s is not None):
        for name in BOUNDARY_FILES:
            path = Path(source).parent / name
            if not path.is_file():
                continue
            try:
                wanted = [c for c in ID_COLUMNS + VERTEX_COLUMNS]
                if path.suffix == ".parquet":
                    import pyarrow.parquet as pq

                    names = set(pq.ParquetFile(path).schema_arrow.names)
                    frame = pd.read_parquet(path, columns=[c for c in wanted if c in names])
                else:
                    frame = pd.read_csv(path, usecols=lambda c: c in wanted)
            except (OSError, ValueError, ImportError):
                continue
            found = centroids(frame)
            if found is not None and len(found) >= MIN_SHARE * n_cells:
                return found, path.name
    return None, None
