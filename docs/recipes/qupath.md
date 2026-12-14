# QuPath

Convention: the record's matrix maps the layer's micrometres to the H&E image's level 0 micrometres. QuPath works in
pixels of the full-resolution image with the origin at the top left corner and y down, in Java 2D coordinates, where an
integer is a pixel's top left corner, the pixel-edge convention of `docs/FORMATS.md`, which the GeoJSON states. The transform written below goes
from the layer's micrometres straight to H&E pixels, using `he_um_per_px` from `project.json`, so the pixel size QuPath
reports for the image does not enter it. A section without a tier is not joined to its image: this recipe stops at it.

Status: the Python below is run by the test and its output is checked against `tissuetie apply`. QuPath and Groovy are
not available on the machine that wrote this recipe, so the Groovy script was not run, and the GeoJSON was checked as
GeoJSON, not imported into QuPath. QuPath 0.5 names are used.

## You need

- A project folder from `tissuetie align` (here `project/`, section `S1`, layer `layer`) and the layer's positions in
  the frame you gave to `tissuetie align` (here `spots.csv`, micrometres).
- QuPath with the H&E open (the same file as `tissue_image` in `project.json`).

## Code

The transform, as a Groovy script. `LAYER_UM_PER_PX` is the size of one unit of the objects' coordinates in micrometres,
read from `project.json`: the layer image's pixel size for a pixel layer (Visium, Visium HD), absent and so 1 for a layer
already in micrometres.

```python
import json
from pathlib import Path

import numpy as np
import tissuetie as tt

PROJECT, SECTION, LAYER = Path("project"), "S1", "layer"

record = tt.read_record(PROJECT, SECTION, LAYER)
assert record["tier"] != "pending" and not record.get("warp"), "a pending section or a warp has no matrix to attach"
pair = next(p for p in tt.read_project(PROJECT)["pairs"] if (p["section"], p["layer"]) == (SECTION, LAYER))
um = pair["he_um_per_px"]
LAYER_UM_PER_PX = pair.get("layer_um_per_px") or 1.0

to_pixels = np.diag([1 / um, 1 / um, 1.0]) @ np.vstack([record["matrix"], [0, 0, 1]]) @ np.diag([LAYER_UM_PER_PX] * 2 + [1.0])
m00, m01, m02 = map(float, to_pixels[0])
m10, m11, m12 = map(float, to_pixels[1])
Path(f"{SECTION}_to_he_pixels.groovy").write_text(f"""import java.awt.geom.AffineTransform
import qupath.lib.objects.PathObjectTools

// {SECTION}/{LAYER}: tier {record['tier']}, {record['residual_um']} um on tissue the fit did not see, tissuetie {record['tissuetie_version']}
def transform = new AffineTransform({m00!r}, {m10!r}, {m01!r}, {m11!r}, {m02!r}, {m12!r})
def selected = getSelectedObjects()
def moved = selected.collect {{ PathObjectTools.transformObject(it, transform, true) }}
removeObjects(selected, true)
addObjects(moved)
fireHierarchyUpdate()
""")
```

The same positions as GeoJSON points in H&E pixels:

```bash
tissuetie export project --kind geojson --section S1 --out export
```

In QuPath: select the objects to move and run the `.groovy` script from the Script editor;
or use File, Import objects (GeoJSON) for `export/S1_layer.geojson`.

## You get

- `S1_to_he_pixels.groovy`: an `AffineTransform` from the layer's coordinates to H&E pixels, with the tier and error in
  a comment. Java's constructor takes `(m00, m10, m01, m11, m02, m12)`, which is what the script passes.
- `export/S1_layer.geojson`: one point per spot, in pixels of level 0, each with its `id` and `window_state`; the section's tier,
  error and the convention are in the file's `tissuetie` member.

## What it does not do

- The Groovy script was not run and the GeoJSON was not imported into QuPath here.
- A warp has no matrix; the assert stops it. Use the GeoJSON, which holds the points with the warp applied.
- Points are points, not discs: a cell's outline or a spot's disc is not created.
- The tier is the section's; per spot there is only `window_state`. The features carry no QuPath object type or class.
