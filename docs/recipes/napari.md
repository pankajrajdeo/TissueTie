# napari

Convention: napari places the centre of pixel i at coordinate i; the record puts the pixel's top left corner there.
The recipe subtracts half a pixel so that the points sit on the pixels the tool measured. Axes are (row, column), that
is (y, x). A section without a tier is not joined to its image: this recipe stops at it.

## You need

- A project folder from `tissuetie align` (here `project/`, section `S1`, layer `layer`) and the layer's positions in
  the frame you gave to `tissuetie align` (here `spots.csv`, micrometres).
- `pip install napari[all] tifffile` for the viewer; the code below runs without a window if you use `ViewerModel`.

## Code

```python
from pathlib import Path

import numpy as np
import pandas as pd
import tifffile
import tissuetie as tt
import zarr
from napari.components import ViewerModel

PROJECT, SECTION, LAYER = Path("project"), "S1", "layer"
SPOT_UM = 55.0

record = tt.read_record(PROJECT, SECTION, LAYER)
assert record["tier"] != "pending" and not record.get("warp"), "a pending section or a warp has no matrix to attach"
pair = next(p for p in tt.read_project(PROJECT)["pairs"] if (p["section"], p["layer"]) == (SECTION, LAYER))
um = pair["he_um_per_px"]

matrix = np.vstack([record["matrix"], [0, 0, 1]])
to_pixels = np.diag([1 / um, 1 / um, 1.0]) @ matrix
centre = np.array([[1, 0, -0.5], [0, 1, -0.5], [0, 0, 1.0]])
swap = np.array([[0, 1, 0], [1, 0, 0], [0, 0, 1.0]])
affine = swap @ centre @ to_pixels @ swap

tif = tifffile.TiffFile(pair["tissue_image"])
pyramid = [zarr.open(tif.series[0].aszarr(level=i), mode="r") for i in range(len(tif.series[0].levels))]
xy = pd.read_csv("spots.csv")[["x", "y"]].to_numpy()

viewer = ViewerModel()
viewer.add_image(pyramid, multiscale=True, rgb=True, name="H&E")
points = viewer.add_points(xy[:, ::-1], name=f"{SECTION} spots", affine=affine, size=SPOT_UM / um,
                           face_color="transparent", border_color="yellow")
```

Where the spots land, in (row, column) of H&E level 0 pixels:

```python
world = np.array([points.data_to_world(p) for p in points.data])
```

For a window, replace `ViewerModel()` by `napari.Viewer()` (after `import napari`) and call `napari.run()`.

## You get

- The H&E as napari's multiscale image, read lazily from the pyramid levels in the file, so a large slide is not loaded
  into memory.
- A points layer holding the spots in the layer's own coordinates, with the record's matrix set as the layer's
  affine. `world` holds (row, column) in H&E pixels of level 0, less half a pixel (napari's pixel centres).
- World coordinates are level 0 pixels of the H&E, so the image layer needs no scale.

## What it does not do

- A warp has no matrix and no napari affine: the assert stops it. Use `tissuetie apply` and add the result as points.
- Colour channels must be last (`YXS`) for `rgb=True`.
- The affine is in the layer; edits you make to the points in napari move the data in the layer's frame, not the record.
