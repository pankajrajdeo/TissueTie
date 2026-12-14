# Image tiles paired with molecules, for model training

Convention: aligned positions are in the H&E image's level 0, origin at its top left corner, x to the right, y down, in the
pixel-edge convention of `docs/FORMATS.md` (an integer coordinate is a pixel's top left corner), so a tile centred on a
position starts at `round(position - size / 2)`. A section without a tier is not joined to its image: no tile is cut from it.

## You need

- A project folder from `tissuetie align` and, for each section, the table of its spots or cells in the frame you gave to
  `tissuetie align` (micrometres; columns `id`, `x` and `y`, one row per spot or cell; `id` is what joins to your
  molecules, and `tissuetie apply` carries it through).
- `pip install tifffile pillow zarr`.

## Code

```python
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import tifffile
import zarr
from PIL import Image

PROJECT, LAYER = Path("project"), "layer"
TABLES = {"S1": "spots.csv", "S2": "spots.csv", "C1": "cells.csv"}
TILE_UM = 112.0
LEVEL = 0
ALLOWED = {"nucleus_verified", "tissue_verified"}
LIMIT = 200
Path("tiles").mkdir(exist_ok=True)
pairs = {(p["section"], p["layer"]): p for p in json.loads((PROJECT / "project.json").read_text())["pairs"]}
rows, skipped = [], []

for section, table in TABLES.items():
    run = subprocess.run(["tissuetie", "apply", str(PROJECT), table, "--section", section, "--layer", LAYER,
                          "--out", f"{section}_aligned.csv"], capture_output=True, text=True)
    if run.returncode:
        skipped.append((section, "no tier", run.stderr.strip()))
        continue
    meta = json.loads(Path(f"{section}_aligned.csv.json").read_text())
    if meta["tier"] not in ALLOWED:
        skipped.append((section, f"tier {meta['tier']} is not in ALLOWED", ""))
        continue
    aligned = pd.read_csv(f"{section}_aligned.csv").set_index("id")
    aligned = aligned[aligned["window_state"] != "inconclusive"]
    if LIMIT:
        aligned = aligned.iloc[:LIMIT]

    with tifffile.TiffFile(pairs[(section, LAYER)]["tissue_image"]) as tif:
        levels = tif.series[0].levels
        step = levels[0].shape[1] / levels[LEVEL].shape[1]
        um_per_px = pairs[(section, LAYER)]["he_um_per_px"] * step
        n = int(round(TILE_UM / um_per_px))
        image = zarr.open(tif.series[0].aszarr(level=LEVEL), mode="r")
        height, width = image.shape[:2]
        folder = Path("tiles") / section
        folder.mkdir(exist_ok=True)
        for name, r in aligned.iterrows():
            left = int(round(r["tissue_x_px"] / step - n / 2))
            top = int(round(r["tissue_y_px"] / step - n / 2))
            if left < 0 or top < 0 or left + n > width or top + n > height:
                skipped.append((section, "tile leaves the image", name))
                continue
            path = folder / f"{name}.png"
            Image.fromarray(np.asarray(image[top:top + n, left:left + n])).save(path)
            rows.append({"section": section, "id": name, "tile": str(path), "tier": meta["tier"],
                         "residual_um": meta["residual_um"], "x_px": r["tissue_x_px"], "y_px": r["tissue_y_px"],
                         "tile_px": n, "tile_um": n * um_per_px, "um_per_px": um_per_px,
                         "tissuetie_version": meta["tissuetie_version"]})

manifest = pd.DataFrame(rows)
manifest.to_csv("tiles/manifest.csv", index=False)
print(len(manifest), "tiles;", len(skipped), "skipped")
```

## You get

- `tiles/<section>/<id>.png`: the H&E tile centred on the aligned position of each spot or cell, `TILE_UM` micrometres
  across, cut from level `LEVEL` of the pyramid (`LEVEL = 0` is the slide's own pixel size).
- `tiles/manifest.csv`: one row per tile with the section, the id from your table, the tile file, the tier, the error in
  micrometres and the pixel size and size of the tile. Join it to your molecules on `section` and `id`.
- `skipped`: sections left out (no tier, or a tier not in `ALLOWED`, with the tool's own sentence), and tiles that
  would leave the image.
- Points in an unread window are not cut. An unread window is one the measurement could not read (`window_state`
  `inconclusive`, a column `tissuetie apply` writes: the window had landmarks and no offset). `LIMIT` is 200 here to keep the demonstration
  short; set it to `None` to cut every point.

## What it does not do

- The unread rule reads the windows the record lists. A point whose `window_state` is `not_listed` or `outside` is cut: no
  claim is made about it either way, and until the measurement lists the fit and select windows that is most of a section.
- A tier is the section's: every tile of a `tissue_verified` section is within 28 micrometres at the 90th percentile of
  windows, not each one. Use `ALLOWED = {"nucleus_verified"}` for work that pairs single cells to their nuclei.
- The tile is axis-aligned and not rescaled. A tile that leaves the image is skipped, not padded.
- A tile is cut from the H&E whatever the tissue under it: a spot on a hole or on glass is cut too.
