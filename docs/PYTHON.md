# TissueTie from Python

The command line is the product; these names are the Python side of the same three steps and nothing else. They are listed
in `tissuetie.__all__` and are stable: a change to one is a change to this file. `import tissuetie` loads none of the heavy
modules; a name is imported when it is first used. Every other name in the package is internal.

| Name | What it is |
| --- | --- |
| `align_section(out, *, molecular, image, section=None, layer=None, ...)` | `tissuetie align` for one section: writes the pair into the project folder `out` and returns the stored record. The keyword arguments are the options of `align` with `-` written as `_` (`um_per_px`, `reference`, `unit`, `pairing`, `table`, `scalefactors`, `coordinate_um_per_px`, `bin_size`, `overlay`, `pixel_size_confirmed`). `allow_warp` is also a keyword; when it is not given, `methods.allow_warp` of the project's `tissuetie.toml` is read before the search, as `tissuetie align` does. |
| `check_section(transform=None, *, molecular, image, ...)` | `tissuetie check`: measures a transform that already exists and returns its record. With `transform` left out and `molecular` a Xenium output folder, the one `*imagealignment.csv` in that folder, else beside the image, is checked; none or several raises `InputError` naming what was found. |
| `read_project(root)` | the project's `project.json` as a dict; each input path is the resolved one, or the one as given when that is the one that still exists. |
| `read_record(root, section, layer=None)` | one section's stored record as a dict, with `tier` the tier the record stores (pending, tissue or nucleus verified; region level only for a layer whose unit is `regions`) and `measured_tier` the same value as stored. A pending record's residual never makes it region level. `reasons` carries the stored codes, including `footprint_conflict` and `scale_conflict`. Raises `ProjectError` naming the sections the project holds. |
| `apply_transform(record, xy)` | points `xy` (N x 2, micrometres of the layer) moved into micrometres of the tissue image's frame by a record, through its base matrix, its warp and its post matrix, in that order, when it has them (`docs/FORMATS.md`). Divide by `he_um_per_px` of the pair for level 0 pixels. |
| `apply_table(root, table, out=None, *, section, ...)` | `tissuetie apply` on a coordinate table; returns the written table and its sidecar. |
| `export(root, kind, out=None, *, sections=None, ...)` | `tissuetie export`: `transforms`, `explorer_csv`, `anndata`, `geojson`, `spatialdata`, `summary` or `report`; returns the files written. |

A section without a tier is refused by `apply_table` and `export` as it is on the command line; `apply_transform` is the bare
arithmetic and does not look at the tier, so read it from `read_record` first.

```python
import numpy as np
import tissuetie as tt

tt.align_section("project", molecular="cells.csv", image="slide.ome.tiff", section="S1", unit="cells")
record = tt.read_record("project", "S1")
assert record["tier"] in ("nucleus_verified", "tissue_verified")
pair = next(p for p in tt.read_project("project")["pairs"] if p["section"] == "S1")
xy_um = np.array([[1200.0, 800.0]])
level0_px = tt.apply_transform(record, xy_um) / pair["he_um_per_px"]
```

The pixel convention of `level0_px` is the pixel-edge convention of `docs/FORMATS.md`. `tests/test_python_api.py` runs this on a
synthetic slide. Nothing here is thread-safe across projects beyond what the command line is: two processes may write one
project folder (it is locked), one process should not run two alignments into one folder from two threads.
