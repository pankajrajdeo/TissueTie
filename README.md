# TissueTie

[![tests](https://github.com/pankajrajdeo/TissueTie/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/pankajrajdeo/TissueTie/actions/workflows/tests.yml)
[![PyPI](https://img.shields.io/pypi/v/tissuetie.svg)](https://pypi.org/project/tissuetie/)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25199794.svg)](https://doi.org/10.5281/zenodo.25199794)
[![licence](https://img.shields.io/badge/licence-BSD--3--Clause-blue.svg)](LICENSE)
[![python](https://img.shields.io/badge/python-3.11%20to%203.13-blue.svg)](pyproject.toml)

**Self-verifying registration of histology images and spatial transcriptomics data**

Align H&E images with spatial transcriptomics data, quantify registration error in micrometres, and determine whether an alignment supports nucleus-level or tissue-level analysis.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/overview-readme-dark.png">
  <img src="docs/figures/overview-readme-light.png" width="880" alt="TissueTie drawn as a flow: an H&E image and a spatial layer that start unaligned go through three steps, propose, measure on windows the fit did not see and verify, and come out as an aligned layer with its nucleus outlines on the H&E, a tier with its error, and exports for scanpy, squidpy, SpatialData, napari, QuPath and R.">
</picture>

<sub>Image: Xenium Prime human cervical cancer FFPE, 10x Genomics, CC BY 4.0; cropped, resampled and overlaid.</sub>

TissueTie places a spatial layer on its H&E image, measures the remaining error in micrometres on tissue it did not use for
the fit, and gives every section a tier, or an explicit refusal when the placement cannot be measured well enough.

## What it does

- **Places** a molecular layer (Xenium, Space Ranger or Visium HD, SpatialData, AnnData or a table of x and y) on its H&E image.
- **Measures the error in micrometres on windows that were not used to fit the placement**, for every candidate, supplied ones included.
- **Awards a tier from that measurement alone**: `nucleus_verified` within 3 µm, `tissue_verified` within 28 µm.
- **Refuses when it cannot measure**: the section is `pending`, with the reasons, and nothing downstream is told to trust it.
- **Checks a placement from any tool**: `tissuetie check` measures a transform that already exists and gives it a tier or a refusal.

| Tier | Error limit | What it permits |
| --- | --- | --- |
| `nucleus_verified` | 3 µm | pair a Xenium cell with its own nucleus; Visium HD bins from 8 µm up can be paired to nuclei |
| `tissue_verified` | 28 µm | the right structure, so use neighbourhoods; spot-level pairing for Visium |
| `pending` | not measured, above 28 µm, or too little of the section read | no pairing; the record says why |

[`docs/TIERS.md`](docs/TIERS.md) has the arithmetic for cells, spots and bins.

## Install

Python 3.11 to 3.13 on Linux, macOS and Windows.

```
pip install tissuetie            # the library and the command line
pip install "tissuetie[app]"     # adds `serve`, the review app's server; the wheel carries the app
pip install "tissuetie[elastic]" # adds the non-rigid refinement (itk-elastix, about 0.9 GB)
pip install "tissuetie[h5ad]"    # adds AnnData .h5ad files (h5py)
pip install "tissuetie[anndata]" # adds `export --kind anndata` (anndata)
pip install "tissuetie[spatialdata]" # adds `export --kind spatialdata` (spatialdata)
pip install "tissuetie[all]"     # every extra above
```

From a checkout, for development:

```
git clone https://github.com/pankajrajdeo/TissueTie.git
cd TissueTie
pip install -e .            # the library and the command line
pip install -e ".[app]"     # adds `serve`, the review app's server
pip install -e ".[elastic]" # adds the non-rigid refinement (itk-elastix, about 0.9 GB)
pip install -e ".[h5ad]"    # adds AnnData .h5ad files (h5py)
pip install -e ".[anndata]" # adds `export --kind anndata` (anndata)
pip install -e ".[spatialdata]" # adds `export --kind spatialdata` (spatialdata)
pip install -e ".[all]"     # every extra above
```

From a checkout the review app is built once with Node 18 or newer and pnpm: `python tools/package_web.py --build`. The other
commands do not need it. More in [`docs/INSTALL.md`](docs/INSTALL.md).

## Quick start

Write a small synthetic sample to try the commands on:

```
tissuetie demo MY_DEMO
```

`demo` prints the commands to run next, and the [tutorial](docs/TUTORIAL.md) explains each line of their output.

**Check an existing Xenium and H&E alignment.** A lab that has already aligned its data can grade that alignment. `check`
measures the transform you have, proposes nothing, and gives it a tier or a refusal:

```
tissuetie check --molecular XENIUM_FOLDER --image SLIDE.ome.tif
```

Given a Xenium output folder, `check` takes the one `*imagealignment.csv` in that folder, else beside the image, and says which
file it is checking. With none or several it stops and lists what it found. To check another transform, give it first:
`tissuetie check TRANSFORM --molecular ... --image ...`, where `TRANSFORM` is a Xenium Explorer alignment CSV, a TissueTie
`transform.json` or six numbers `a,b,tx,c,d,ty`. The command exits with 0 when the placement is verified and 1 when it is not.
The cells of the sample sit 900 µm and 600 µm away from where its slide has them, and these six numbers undo that:

```
tissuetie check 1,0,-900,0,1,-600 --molecular MY_DEMO/cells --image MY_DEMO/slide.ome.tiff
```

**Align data that is not aligned yet.** On your own data it is two commands:

```
tissuetie align SPACE_RANGER_FOLDER_OR_XENIUM_FOLDER_OR_CELL_TABLE --image SLIDE.ome.tif --out PROJECT
tissuetie serve PROJECT
```

Give the files as the vendor ships them: a Xenium folder, a Space Ranger or Visium HD folder or its `tissue_positions` file, a
SpatialData `.zarr`, an AnnData `.h5ad` with `obsm/spatial`, or a table of x and y in micrometres
([`docs/FORMATS.md`](docs/FORMATS.md)). `serve` opens the review app in your browser and listens on this machine only. Add `--report quality.html` to `align` or `check`
for one self-contained HTML quality report of that section (the tier, the error with its limit, a map of the windows, the overlay
and what was checked); it opens from disk with no network, and `tissuetie export PROJECT --kind report` writes one for a whole project.

| Command | Does |
| --- | --- |
| `tissuetie align` | proposes placements, measures each, writes the project folder |
| `tissuetie check` | measures a transform you already have, from any tool, and gives it a tier or a refusal |
| `tissuetie apply` | moves a table of coordinates with a stored transform |
| `tissuetie export` | writes transforms, a Xenium Explorer CSV, AnnData, GeoJSON, a SpatialData object, the summary table or the HTML quality report |
| `tissuetie serve` | the review app: the overlay, what was tried, and manual correction with the score updating |

The [recipes](docs/recipes/README.md) use the output in scanpy, squidpy, SpatialData, napari, QuPath, Xenium Explorer and R.

## Output

`align` writes the project folder:

| File | Holds |
| --- | --- |
| `PROJECT/project.json`, `PROJECT/summary.tsv` | the inputs with their SHA-256, the settings, and one row per section with its tier and error |
| `PROJECT/sections/<section>/<layer>/transform.json` | the transform, the measured error, the tier or the reasons for `pending`, and the history |
| `PROJECT/sections/<section>/<layer>/measurement.json` | the windows the number came from, each `measured`, `inconclusive` or `not_measurable` |
| `PROJECT/sections/<section>/<layer>/overlay.jpg` | the layer's points over the image (`--no-overlay` skips it) |

## How it works

1. **Candidates** come from the supplied alignment files, from matched image features, from the layer's footprint against the
   tissue outline and, optionally, from a non-rigid refinement. None is trusted.
2. **Windows.** The slide is cut into 160 µm windows on a checkerboard. Each window has one role: fit (half of them), select
   (a quarter) or report (a quarter). The three sets are disjoint.
3. **Measurement.** In each window the offset between the layer's landmarks and the H&E nuclei is read. A window is measured,
   inconclusive or not measurable, and inconclusive windows lower the coverage and never the error.
4. **Choice.** Candidates are fitted on the fit windows and chosen on the select windows; one replaces the start only when it
   measurably beats it there.
5. **Polish.** A last fit from the window offsets corrects the chosen placement.
6. **Tier.** The error and the tier come from the report windows alone, read once on the locked placement. A tier needs 90
   percent of the measured windows within the limit, enough coverage and no large unread region.

[`docs/MEASUREMENT.md`](docs/MEASUREMENT.md) gives the statistic and where each threshold comes from.

## Benchmark

TissueTie was benchmarked against nine other tools and on twelve Xenium sections that were not seen during development. The
results are in the paper, which is in preparation. The benchmark code is in [`benchmarks/`](benchmarks/README.md), and the datasets
with their licences are listed in [`benchmarks/DATA_SOURCES.tsv`](benchmarks/DATA_SOURCES.tsv).

## Limits

- **Benchmarked on Xenium.** Other cell-resolution layers are read and measured the same way, and no benchmark backs them.
- **Visium HD placements are verified, not recovered.** From a wrong start the section ends `pending`.
- **A section with no image features, started from a wrong placement, stays `pending`.**
- **A tier covers the tissue that could be read**, on windows not used to fit. The record says how much of the section that is.

## Documentation

[`docs/README.md`](docs/README.md) indexes everything by reader. The four most used are
[`docs/TUTORIAL.md`](docs/TUTORIAL.md), [`docs/FORMATS.md`](docs/FORMATS.md), [`docs/MEASUREMENT.md`](docs/MEASUREMENT.md) and
[`docs/recipes/`](docs/recipes/README.md).

## Citing

If you use TissueTie, please cite it. A paper is in preparation; until it is public, cite the software (GitHub's "Cite this
repository" button gives the same entry in other formats):

```bibtex
@software{rajdeo2026tissuetie,
  author    = {Rajdeo, Pankaj},
  title     = {{TissueTie}: Self-verifying registration of histology images and spatial transcriptomics data},
  year      = {2026},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.25199794},
  url       = {https://github.com/pankajrajdeo/TissueTie}
}
```

The DOI [10.5281/zenodo.25199794](https://doi.org/10.5281/zenodo.25199794) always points to the latest version. The version that produced the benchmark, 0.1.0, is
archived as [10.5281/zenodo.25199795](https://doi.org/10.5281/zenodo.25199795).

## Licence

[BSD 3-Clause](LICENSE). The benchmark datasets keep their own licences: [`docs/DATA_LICENCES.md`](docs/DATA_LICENCES.md).

## Repository layout

```
src/tissuetie/   the package: transforms, measurement, tiers, proposers, readers, export, the review app's server
tests/           the test suite (CI runs it on Linux, macOS and Windows)
docs/            documentation, indexed in docs/README.md
examples/        a runnable example that needs no download
benchmarks/      dataset sources and licences, comparator adapters, calibration and validation experiments, and their job scripts
web/             the review app (React), built once with tools/package_web.py
tools/           packaging scripts
```
