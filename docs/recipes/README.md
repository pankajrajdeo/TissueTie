# Recipes: using TissueTie's output in other programs

One short recipe for each program that receives an alignment, and one for running `tissuetie align` over a folder of
sections. Every code block in these files is run by `tests/test_recipes.py` on a small synthetic project built by the real
pipeline (`tests/recipes_project.py`, which reuses `tests/synthetic_registration.py`), so a recipe cannot drift from what the
tool writes.

| Recipe | Program | Tested here |
| --- | --- | --- |
| [scanpy.md](scanpy.md) | scanpy, AnnData: `export --kind anndata` onto your object, `sc.pl.spatial` on the H&E | yes |
| [squidpy.md](squidpy.md) | squidpy: `sq.pl.spatial_scatter` and image features per spot | yes |
| [spatialdata.md](spatialdata.md) | SpatialData: `export --kind spatialdata`, the H&E as an image, points and shapes with the record as a transformation | yes |
| [napari.md](napari.md) | napari: the H&E pyramid and a points layer with the record as its affine | yes, with `ViewerModel` (no window opened) |
| [qupath.md](qupath.md) | QuPath: a Groovy `AffineTransform` and `export --kind geojson` points in image pixels | the files are generated and checked; the Groovy was not run and the GeoJSON was not imported into QuPath |
| [xenium_explorer.md](xenium_explorer.md) | Xenium Explorer: the alignment CSV | the file is checked against its definition; not loaded into Explorer |
| [r.md](r.md) | Seurat, Giotto, SpatialFeatureExperiment | Seurat yes; Giotto and SpatialFeatureExperiment untested (not installed) |
| [tiles.md](tiles.md) | tiles paired with molecules for model training | yes |
| [batch.md](batch.md) | shell loop, Snakemake, Nextflow | shell loop and Snakemake yes; Nextflow untested (not installed) |

## The convention every recipe uses

- Aligned positions are in the H&E image's level 0: origin at the top left corner, x to the right, y down, in
  micrometres (`tissue_x_um`, `tissue_y_um`) or pixels (`tissue_x_px`, `tissue_y_px`, the micrometres over `he_um_per_px`
  of `project.json`). Pixels are in the pixel-edge convention settled in `docs/FORMATS.md` and written into every export:
  an integer coordinate is a pixel's top left corner, pixel i spans i to i + 1 and its centre is i + 0.5. A program whose
  integer coordinate is the pixel's centre (napari) gets half a pixel subtracted, and the recipe says so.
- A record's `matrix` maps the layer's micrometres to the H&E's micrometres. A record with a `warp` has no single matrix:
  the recipes that need a matrix stop at it, and `tissuetie apply` moves points through the warp.
- A section without a tier (`pending`) is not joined to its image. `tissuetie apply` and `tissuetie export` refuse it;
  the recipes either leave it out or stop at it. A tier belongs to a section: every spot or cell of a section carries
  its section's tier and error. `region_level` is a tier, and it is the right piece of tissue only; most recipes keep only
  `nucleus_verified` and `tissue_verified`.

## Files the recipes read

| File | Written by | What the recipes use |
| --- | --- | --- |
| `project.json` | `tissuetie align` | per section and layer: `tissue_image`, `he_um_per_px` |
| `sections/<s>/<l>/transform.json` | `tissuetie align` | the section's `tier`, `residual_um`, `matrix`, `tissuetie_version` |
| `sections/<s>/<l>/measurement.json` | `tissuetie align` | `measurement.window_map`: the 160 micrometre windows the published number came from, each `measured`, `inconclusive` or `not_measurable` |
| `<out>/<s>_<l>.json` | `tissuetie export --kind transforms` | the same record with the tier after the region rule; pending sections are left out |
| `<out>/<s>_imagealignment.csv` | `tissuetie export --kind explorer_csv` | the Xenium Explorer matrix |
| `<out>/<s>_<l>.h5ad` | `tissuetie export --kind anndata` | one section for scanpy and squidpy: pixels, thumbnail, scale factors, tier |
| `<out>/<s>_<l>.geojson` | `tissuetie export --kind geojson` | the points in H&E pixels for QuPath |
| `<out>/<s>_<l>.zarr` | `tissuetie export --kind spatialdata` | the H&E, the points and the stored affine as a SpatialData object |
| `<out>.csv` and `<out>.csv.json` | `tissuetie apply` | the points in H&E micrometres and pixels, `window_state` per point, and the tier, error and version |
| `PROJECT/summary.tsv` | `tissuetie align` | one row per section and layer |

## Tested with

macOS (Intel), Python 3.11.13, in a separate virtual environment: numpy 2.3.5, pandas 2.3.3, anndata 0.12.19, scanpy 1.11.5,
squidpy 1.8.2, spatialdata 0.7.3, dask 2026.1.1, zarr 3.1.6, tifffile 2026.3.3, napari 0.10.0, snakemake 9.27.2.
R 4.5.1 with Seurat 5.3.0, SeuratObject 5.1.0, png 0.1.8 and jsonlite 2.0.0. TissueTie from this repository, run before its version was set to 0.1.0.

On an Intel Mac with Python 3.13 the newest llvmlite has no wheel: pin `llvmlite==0.45.1` or use
Python 3.11. The first `import scanpy` takes about half a minute.

Run them with `pip install -e ".[h5ad,anndata]" pytest scanpy squidpy spatialdata napari snakemake` in a fresh environment,
then `python -m pytest -q -p no:cacheprovider tests/test_recipes.py`. A test is skipped, with the package named, when
its package is not installed, so the main suite stays green without them. The tests build the synthetic project once
(about 40 seconds).

Not run: QuPath and its Groovy script, Xenium Explorer, Giotto, SpatialFeatureExperiment, Nextflow (none installed here), and
any real slide. The synthetic slide is 3600 by 3000 pixels at 0.5 micrometre; a real slide is far larger, and the recipes
that read the slide read it lazily from the pyramid, except the thumbnails of `scanpy.md` and `r.md`, which load one level.

## What TissueTie does not write yet

- The windows of the select and fit sets in `window_map`: until the measurement lists them, `window_state` is `not_listed`
  for a point in such a window, and the unread-area rule of `tiles.md` covers only the listed windows.
- A way to merge the project folders of runs made in separate directories (Nextflow tasks, jobs on several nodes).
