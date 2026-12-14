# R: Seurat, Giotto, SpatialFeatureExperiment

Convention: aligned positions are in the H&E image's level 0, origin at its top left corner, x to the right, y down, in the
pixel-edge convention of `docs/FORMATS.md` (an integer coordinate is a pixel's top left corner). A section without a tier is not
joined to its image: `tissuetie apply` refuses it and nothing below is written for it.

Status: the Seurat recipe was run (R 4.5.1, Seurat 5.3.0, SeuratObject 5.1.0 on macOS). The Giotto and
SpatialFeatureExperiment blocks are **untested: those packages are not installed on the machine that wrote this recipe.**
The two blocks are the packages' documented constructors fed with the same table, and may need small changes.

## You need

- A project folder from `tissuetie align` (here `project/`, section `S1`, layer `layer`) and the layer's positions in
  the frame you gave to `tissuetie align` (here `spots.csv`, micrometres).
- R with Seurat and `png`; Python with `tissuetie[anndata]` and `pillow` for the one step that writes the thumbnail.
- R cannot read an OME-TIFF pyramid by itself, so the slide's thumbnail comes from the AnnData export and is written as a PNG.

## Code

The aligned positions, and a folder in the layout Seurat's `Read10X_Image` reads (positions in H&E pixels, a thumbnail
of the slide, and its scale factors), the thumbnail and scale factors coming from `export --kind anndata`:

```bash
tissuetie apply project spots.csv --section S1 --layer layer --out aligned.csv
tissuetie export project --kind anndata --section S1 --out export
```

```python
import json
from pathlib import Path

import anndata as ad
import pandas as pd
from PIL import Image

aligned = pd.read_csv("aligned.csv")
block = ad.read_h5ad("export/S1_layer.h5ad").uns["spatial"]["S1"]
scalefactors = {k: float(v) for k, v in block["scalefactors"].items()}
folder = Path("spatial")
folder.mkdir(exist_ok=True)
Image.fromarray(block["images"]["hires"]).save(folder / "tissue_lowres_image.png")
(folder / "scalefactors_json.json").write_text(json.dumps({
    "spot_diameter_fullres": scalefactors["spot_diameter_fullres"], "fiducial_diameter_fullres": scalefactors["spot_diameter_fullres"],
    "tissue_hires_scalef": scalefactors["tissue_hires_scalef"], "tissue_lowres_scalef": scalefactors["tissue_hires_scalef"]}))
pd.DataFrame({"barcode": [f"spot{i}-1" for i in range(len(aligned))], "in_tissue": 1, "array_row": 0,
              "array_col": range(len(aligned)), "pxl_row_in_fullres": aligned["tissue_y_px"],
              "pxl_col_in_fullres": aligned["tissue_x_px"]}).to_csv(folder / "tissue_positions.csv", index=False)
```

Seurat, with the counts of your own object in place of the random ones:

```r
library(Seurat)
positions <- read.csv("spatial/tissue_positions.csv")
counts <- matrix(rpois(5 * nrow(positions), 2), nrow = 5, dimnames = list(paste0("gene", 1:5), positions$barcode))
obj <- CreateSeuratObject(counts, assay = "Spatial")
image <- Read10X_Image("spatial", image.name = "tissue_lowres_image.png", filter.matrix = FALSE)
image <- image[Cells(obj)]
DefaultAssay(image) <- "Spatial"
obj[["slice1"]] <- image
write.csv(GetTissueCoordinates(obj[["slice1"]]), "seurat_coordinates.csv")
png("seurat_spatial.png", 900, 700)
print(SpatialFeaturePlot(obj, features = "nCount_Spatial", pt.size.factor = 1.2))
dev.off()
```

Giotto (untested):

```r untested
library(Giotto)
aligned <- read.csv("aligned.csv")
locs <- data.frame(sdimx = aligned$tissue_x_px, sdimy = -aligned$tissue_y_px, cell_ID = colnames(counts))
gobj <- createGiottoObject(expression = counts, spatial_locs = locs)
```

SpatialFeatureExperiment (untested), in micrometres of the H&E frame:

```r untested
library(SpatialFeatureExperiment)
aligned <- read.csv("aligned.csv")
col_data <- DataFrame(x = aligned$tissue_x_um, y = aligned$tissue_y_um, row.names = colnames(counts))
sfe <- SpatialFeatureExperiment(list(counts = counts), colData = col_data, spatialCoordsNames = c("x", "y"), unit = "micron")
```

## You get

- A Seurat object whose `slice1` image is the H&E thumbnail with the spots on it, plus `seurat_spatial.png`.
  `GetTissueCoordinates` returns the level 0 pixel coordinates with Seurat's names: its `x` is `tissue_y_px` (the row)
  and its `y` is `tissue_x_px` (the column). Seurat scales them by `tissue_lowres_scalef` when it draws.
- In Giotto (untested) the y axis is negated because Giotto draws y upward; in SpatialFeatureExperiment (untested) the
  positions are micrometres of the H&E's frame, y down.

## What it does not do

- The tier, error and version are not stored in the object. Add `meta <- jsonlite::read_json("aligned.csv.json")` and
  `obj$tier <- meta$tier` (and `meta$residual_um`) yourself.
- A tier belongs to a section, not to a spot; `aligned.csv` holds `window_state` per spot, which the object does not.
- Seurat's thumbnail is drawn assuming the pixel-centre convention of an image library, so a point can be half a
  thumbnail pixel from where the pixel-corner convention puts it.
- A fake `array_row` and `array_col` are written because Seurat's reader asks for them; they are not a lattice.
