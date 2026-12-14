# Xenium Explorer

Convention: the CSV is a 3 by 3 matrix in the direction Xenium Explorer's own alignment files have, from H&E pixels to
Xenium morphology image pixels, both in pixel-edge pixels of level 0 with the origin at the top left corner and y down
(`docs/FORMATS.md`, which also says that Explorer's own pixel-centre convention was not measured, so the file adds no half
pixel and its sidecar `explorer/C1_imagealignment.csv.json` states the convention). A section without a tier is not joined to its image: `tissuetie export` leaves it out and says so.

Status: the file is written by the tool and checked here against its own definition. Xenium Explorer is not available on
the machine that wrote this recipe, so loading the file into Explorer was not run here. The direction was measured on
real files from three Explorer versions (`docs/FORMATS.md`).

## You need

- A project folder from `tissuetie align` whose layer is cells (here `project/`, section `C1`).
- The Xenium morphology image's pixel size, 0.2125 micrometres for Xenium. When the project was aligned from the Xenium
  folder, the tool read it from `experiment.xenium` and the option can be left out.

## Code

```bash
tissuetie export project --kind explorer_csv --section C1 --fixed-um-per-px 0.2125 --out explorer
ls explorer
```

A check you can run on any exported file: the matrix's scale times the Xenium pixel size is the H&E pixel size.

```python
import numpy as np
import tissuetie as tt

matrix = np.loadtxt("explorer/C1_imagealignment.csv", delimiter=",")
pair = next(p for p in tt.read_project("project")["pairs"] if p["section"] == "C1")
print(matrix.shape, matrix[0, 0] * 0.2125, pair["he_um_per_px"])
assert matrix.shape == (3, 3) and abs(matrix[0, 0] * 0.2125 / pair["he_um_per_px"] - 1) < 0.01
```

In Xenium Explorer, add the H&E image to the Xenium dataset and, when it asks how to align it, choose to import an
alignment file and select `explorer/C1_imagealignment.csv`. Menu wording differs between Explorer versions.

## You get

- `explorer/C1_imagealignment.csv`: three lines of three numbers, and `C1_imagealignment.csv.json` beside it with the tier,
  both pixel sizes, the direction and the pixel convention. A section at region level is written as
  `C1_imagealignment__region_only.csv`; a pending section is not written (`NOT_EXPORTED.txt` lists it).

## What it does not do

- Only cell layers with an affine transform are exported. A spots layer is skipped, and a warp has no Explorer matrix
  (the transforms export holds it).
- The tier and error are not in the CSV; the sidecar holds the tier, and `--kind transforms` holds the error.
- Explorer's half-pixel convention was not measured; a half pixel is 0.1 to 0.14 micrometre (`docs/FORMATS.md`).
