# SpatialData

Convention: the record's matrix maps the layer's micrometres to the H&E image's level 0 micrometres (origin at the top
left corner, x to the right, y down); pixels are in the pixel-edge convention of `docs/FORMATS.md`. A section without a
tier is not joined to its image: this recipe stops at it.

## You need

- A project folder from `tissuetie align` (here `project/`, section `S1`, layer `layer`) and the layer's positions in
  the frame you gave to `tissuetie align` (here `spots.csv`, micrometres).
- `pip install spatialdata tifffile` (tested versions: `docs/INSTALL.md`).

## Code

`tt.read_record` returns the stored record with the tier it earns; the assert stops a section without one.

```python
from pathlib import Path

import dask.array as da
import numpy as np
import pandas as pd
import tifffile
import tissuetie as tt
import zarr
from spatialdata import SpatialData, transform
from spatialdata.models import Image2DModel, PointsModel, ShapesModel
from spatialdata.transformations import Affine, Identity, Scale, get_transformation

PROJECT, SECTION, LAYER = Path("project"), "S1", "layer"
SPOT_UM = 55.0

record = tt.read_record(PROJECT, SECTION, LAYER)
assert record["tier"] != "pending" and not record.get("warp"), "a pending section or a warp has no matrix to attach"
pair = next(p for p in tt.read_project(PROJECT)["pairs"] if (p["section"], p["layer"]) == (SECTION, LAYER))
um = pair["he_um_per_px"]
to_tissue = Affine(np.vstack([record["matrix"], [0, 0, 1]]), input_axes=("x", "y"), output_axes=("x", "y"))
```

The image keeps its own pixels; only a scale to micrometres is attached.

```python
tif = tifffile.TiffFile(pair["tissue_image"])
level0 = da.from_zarr(zarr.open(tif.series[0].aszarr(level=0), mode="r"))
image = Image2DModel.parse(level0, dims=("y", "x", "c"), scale_factors=[2, 2, 2],
                           transformations={"tissue_um": Scale([um, um], axes=("x", "y"))})
```

The points stay in the layer's own micrometres; the record's matrix is the transformation to the shared system.

```python
xy = pd.read_csv("spots.csv")[["x", "y"]]
both = {"layer_um": Identity(), "tissue_um": to_tissue}
points = PointsModel.parse(xy, transformations=both)
discs = ShapesModel.parse(xy.to_numpy(), geometry=0, radius=SPOT_UM / 2, transformations=both)
sdata = SpatialData(images={"he": image}, points={"spots": points}, shapes={"spot_discs": discs})
sdata.write("section.zarr", overwrite=True)
placed = transform(sdata["spots"], to_coordinate_system="tissue_um").compute()
```

## You get

- `section.zarr` with the H&E (level 0 plus three downsampled levels computed by SpatialData, not resampled from the
  record), spots as points and as discs, and two coordinate systems: `layer_um` (the molecular layer as given) and
  `tissue_um` (the H&E in micrometres). `placed` holds the spots in `tissue_um`.
- Level 0 stays at its own pixel size; the image is not warped or resampled to the layer.

## What it does not do

- The record's tier, error and version are in `record`, not in the SpatialData object. Put them in
  `sdata.attrs` yourself if the file is shared.
- A section whose transform is a warp has no matrix (the assert stops it). Run `tissuetie apply` on the table and store
  the result with an identity transformation instead.
- SpatialData's rasterising code treats an integer coordinate as a pixel edge, the same convention as the record. That
  was read in its source, not tested against an image.
- A section with the tier `region_level` is right to the piece of tissue only; its `record["tier"]` says so.
