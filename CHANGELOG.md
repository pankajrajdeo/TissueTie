# Changelog

## 0.2.0

Measurements, tiers, reasons and the contents of `transform.json`, `measurement.json` and the summary table are unchanged from 0.1.1; the
three features only add options and outputs, and the existing printed lines of `demo`, `align` and `check` are as they were.

- `tissuetie check` can be given no transform when `--molecular` is a Xenium output folder: it checks the one
  `*imagealignment.csv` in that folder, else beside the image, and prints one line saying which file. With none or several it
  exits with 2 and lists what it found and the explicit command. `--alignment FILE` is an alias for the positional transform, and a
  transform given first is always the one checked.
- `tissuetie align --report FILE.html`, `tissuetie check --report FILE.html` and `tissuetie export PROJECT --kind report`
  write one self-contained HTML quality report: the tier with its shape, the verdict, the reported error, the share measured and
  the largest unread share each beside its limit, a map of the windows by state and role, the overlay, the reasons and `Next:`
  lines, and what was checked (the transform's source, the inputs with their SHA-256, the settings that differ from the defaults,
  the version). No network, light and dark, readable at 390 px and in print. Off unless asked for.
- `tissuetie export PROJECT --kind spatialdata` writes a SpatialData object (`<section>_<layer>.zarr`) with the H&E, the points
  and the stored affine as the transformation from the layer's frame to the image's, behind the new optional extra
  `spatialdata` (also in `all`). The SpatialData recipe is now two short blocks.
- `docs/TUTORIAL_XENIUM.md`: the same steps on one public 10x Xenium section, with the output of `check`, both `align` commands and
  the report export from a run on the cluster. The download and SpatialData steps were not run there.

## 0.1.1

Results are unchanged from 0.1.0 on Linux and macOS; the numbers in the paper were produced with 0.1.0.

This is the first version on PyPI: `pip install tissuetie`. The wheel carries the built review app.

- The package imports on a system without the Unix-only `resource` module (Windows): the stage clock then records no memory
  figure. Nothing changes on Linux and macOS, where every reported number was produced.
- Windows is supported: the pyramid writer releases its memory maps before it removes their work files, project files are
  locked with `msvcrt` where `fcntl` is missing, and the commands that `demo` prints use double quotes there. The test suite
  passed on the GitHub Actions Windows runner with Python 3.11, 3.12 and 3.13; the extras `elastic`, `h5ad` and `anndata`, the
  review app in a browser and the recipes that need R, napari or spatialdata were not exercised there (`docs/INSTALL.md`).
  Nothing changes on Linux and macOS.
- The one test that fails under OpenCV 5 is marked as an expected failure there, with the behaviour described in
  `docs/INSTALL.md`.

## 0.1.0

First version. Version 0.1.0 was not published to a package index; it is installed from a checkout (see the README).

Commands (`tissuetie --help`):

- `demo` writes a small synthetic sample to try the commands on.
- `align` proposes placements for one section, measures each on windows not used to choose the fit and writes a project
  folder: the transform, the measured error, the tier and an overlay picture.
- `check` measures a transform that already exists (a TissueTie `transform.json`, a Xenium Explorer alignment CSV or six
  numbers), whichever tool made it, and exits 0 when it is verified and 1 when it is not.
- `apply` moves a table of coordinates with a stored transform.
- `export` writes `transforms`, `explorer_csv`, `anndata`, `geojson` or `summary` from a project.
- `serve` (and `review`, the same call with the folder required) serves the review app and its API on the local machine only.
- The Python names `align_section`, `check_section`, `read_project`, `read_record`, `apply_table`, `export` and
  `apply_transform` (`docs/PYTHON.md`).

Readers: Space Ranger and Visium HD folders and `tissue_positions` files, Xenium folders, SpatialData `.zarr` folders and
`.zarr.zip`, AnnData `.h5ad` with `obsm/spatial` (extra `h5ad`), and a table of x and y in micrometres. Tissue images are read
as pyramids or as plain PNG, JPEG and TIFF. Direction, units and frame of each vendor file were settled by
measurement (`docs/FORMATS.md`).

Method: candidates come from supplied alignment files, matched image features, the layer's footprint against the tissue
outline and an optional non-rigid refinement (extra `elastic`). Each is measured on a checkerboard of 160 um windows split into
fit, select and report windows; the placement is chosen on the select windows, polished, and its error is read on the report
windows. The tiers are `nucleus_verified` (3 um), `tissue_verified` (28 um), `region_level` (stored only for a layer that is
regions) and `pending`, which is the refusal and carries its reasons. `docs/MEASUREMENT.md` gives the statistic and where each
threshold comes from.

Benchmarked: public Xenium sections (14 development, 4 seen before the code was frozen, 12 never seen before it was frozen),
one Visium HD pair for the file formats and the wrong-start behaviour, and a set of lung sections used as guards, against nine
other tools. The results are in the paper, which is in preparation; the benchmark code is in `benchmarks/`.

Known limits are listed in the README.
