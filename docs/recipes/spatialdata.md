# SpatialData

Convention: the record's matrix maps the layer's micrometres to the H&E image's level 0 micrometres (origin at the top
left corner, x to the right, y down); pixels are in the pixel-edge convention of `docs/FORMATS.md`. A section without a
tier is not joined to its image: `tissuetie export` refuses it, and this recipe stops there.

## You need

- A project folder from `tissuetie align` (here `project/`, section `S1`, layer `layer`) and the molecular files it was made
  from, still where `project.json` says.
- `pip install 'tissuetie[spatialdata]'` (tested versions: `docs/INSTALL.md`).

## Code

One command writes the object for a section:

```bash
tissuetie export project --kind spatialdata --section S1 --out export
```

Then read it and move the points into the image's frame:

```python
import spatialdata as sd
from spatialdata import transform

sdata = sd.read_zarr("export/S1_layer.zarr")
placed = transform(sdata["points"], to_coordinate_system="tissue_um").compute()
```

To put the same placement on a table of your own in the layer's frame, take the stored transformation from the object:

```python
import pandas as pd
from spatialdata.models import PointsModel
from spatialdata.transformations import Identity, get_transformation

to_tissue = get_transformation(sdata["points"], to_coordinate_system="tissue_um")
mine = PointsModel.parse(pd.read_csv("spots.csv")[["x", "y"]], transformations={"layer_um": Identity(), "tissue_um": to_tissue})
sdata["mine"] = mine
mine_placed = transform(sdata["mine"], to_coordinate_system="tissue_um").compute()
```

## You get

- `export/S1_layer.zarr` with the H&E as `he` (level 0 plus three downsampled levels computed by SpatialData, not resampled
  from the record), the layer's positions as `points` (columns `x`, `y`, `id` and `window_state`) and, for spots and bins,
  as discs in `discs`; and two coordinate systems: `layer_um` (the molecular layer as given) and `tissue_um` (the H&E in
  micrometres). `placed` holds the positions in `tissue_um`.
- The record's stored affine as the transformation of `points` and `discs` to `tissue_um`, and a scale of the H&E's pixel
  size as the transformation of `he` to `tissue_um`. Level 0 stays at its own pixel size; the image is not warped or
  resampled to the layer.
- The tier, error, version and pixel convention in `sdata.attrs["tissuetie"]`.

## What it does not do

- A section whose transform is a warp has no matrix. The object then holds the positions already moved by the warp, with
  an identity transformation to `tissue_um` and no `layer_um` system, and says so in `sdata.attrs["tissuetie"]`.
- A project whose data-use terms forbid showing the image gets the object without `he`, and says so in the same place.
- SpatialData's rasterising code treats an integer coordinate as a pixel edge, the same convention as the record. That
  was read in its source, not tested against an image.
- A section with the tier `region_level` is written with `__region_only` in the file name, and its tier is in the attributes.
- The recipe does not write a count matrix: add your table with `sdata.tables`, keyed to the point `id`.
