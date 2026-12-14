# Vendor file formats: direction, units, frame

What each file maps, in which units, and what was measured to find out. A reading is accepted into the code only when
a measurement on a real file chose it. Measurements ran on the authors' cluster (10 December 2026) on files already on the
archive (`<benchmark_archive>/sets`); nothing was downloaded. The
scripts are in `benchmarks/io_checks/`, the pictures made there are not distributed, because the dataset terms decide whether a picture of a dataset may be published.

## The measurement used to settle a direction

Both readings of a file were applied to the nuclei centroids of the Xenium cell table (30,000 sampled cells). For each
reading the mean haematoxylin density (Ruifrok colour deconvolution, H channel, smoothed at 1 px of a ~1.1 µm/px level)
was taken at the placed nuclei and compared with 12 copies of the same points displaced by 100 to 300 µm. The score is
the z against the displaced copies; the share of nuclei that land inside the image is reported beside it. A reading
that is right puts nuclei on dark nuclei and keeps them in the image; the wrong one does neither. A shift scan around
the winner then looked for a residual offset.

## Xenium Explorer image alignment (`*_he_imagealignment.csv`)

| | |
| --- | --- |
| Direction | The 3x3 matrix maps **H&E pixels to Xenium morphology-image pixels**. A Xenium nucleus is placed on the H&E by its inverse. |
| Units | Both sides in pixels. Xenium pixel 0.2125 µm (`experiment.xenium`, `pixel_size`); H&E pixel is level 0 of the slide, from OME `PhysicalSizeX/Y` (0.2738 or 0.3638 µm in these files). |
| Frame | Origin top left, y down, both images. |
| Check inside the file | the matrix's scale times 0.2125 µm equals the H&E µm per pixel (1.2896 x 0.2125 = 0.2740; slide 0.2738). |
| Writer | `export.explorer_matrix` writes `diag(1/fixed_um) @ inv(T) @ diag(he_um)`, the same direction. Round-trip test `tests/test_input_output.py`. |
| Pixel-centre convention | The matrix is written in the pixel-edge convention on both images (see the section below), which the writer and the overlay keep consistent; Xenium Explorer's own convention is not measured. The offset scan resolves about 1 µm, and a half pixel (0.1 to 0.14 µm) is below that, so a real file cannot settle it. If Explorer's integer coordinate were a pixel's centre, the translation would differ by 0.5 (I - A) pixels, A being the matrix's linear part. The sidecar `<name>.csv.json` says so. |

Evidence, three software versions, one dataset each:

| Software | Set | z, H&E to Xenium (reading A) | z, Xenium to H&E (B) | In image, A / B | Best shift from the file's position |
| --- | --- | --- | --- | --- | --- |
| Xenium-1.0.1 | breast_rep1 | 28.0 | -0.2 | 1.00 / 0.23 | 0 um |
| xenium-2.0.0.10 | crc_io | 31.4 | 0.6 | 1.00 / 0.28 | 1 um in x and y (score 0.637 to 0.644, within the scan step) |
| xenium-3.0.0.15 | breast_5k | 55.7 | 0.5 | 1.00 / 0.28 | 0 um |

The pictures of both readings on the slide and of the nuclei on the winning reading are not distributed. The earlier reader of this package
accepted either reading and let the measurement choose; the earlier writer wrote the other direction and is fixed.
What this does not show: Explorer files made by other versions, or from a manual alignment of a flipped slide.

## Xenium Explorer keypoints (`*_he_imagealignment_keypoints.csv`)

Columns `fixedX, fixedY` are Xenium morphology pixels; `alignmentX, alignmentY` are H&E level-0 pixels. Verified on
the colorectal set xenium-2.0.0.10 (`crc_P1`, 8 keypoints): reading A scores z = 38.8 and keeps 100 percent of nuclei
in the image, the swapped reading z = 0.3 and 23 percent. The fitted scale fixed to alignment is 0.7759, and
0.2125 / 0.7759 = 0.2739 µm per H&E pixel, the OME value (0.27378). The similarity fit leaves a worst keypoint error
of 2.25 H&E pixels (about 0.6 µm).

## Space Ranger (Visium) spatial folder

`tissue_positions(.csv|_list.csv)`: `array_row, array_col` and full-resolution pixel position
(`pxl_row_in_fullres, pxl_col_in_fullres`, x is the column). `scalefactors_json.json`: `spot_diameter_fullres`,
`tissue_hires_scalef`, `tissue_lowres_scalef`; newer versions add `microns_per_pixel`. Pitch by platform:

| Platform | Lattice | Pitch | Where the pixel size comes from, in order |
| --- | --- | --- | --- |
| Visium | staggered hexagonal, `array_col` steps by 2 | 100 µm | `microns_per_pixel`, then the lattice step against 100 µm, then the declared size |
| Visium HD | square grid of bins, `array_col` steps by 1 | the bin size (`bin_size_um` in the scale factors, 2, 8 or 16 µm) | `microns_per_pixel`, then the lattice step against `bin_size_um` |

The earlier code took the Visium step (two columns, 100 µm) for every platform; on a Visium HD grid two columns are
two bins, so the pixel size came out 100 / (2 x bin size) times too large (25 times for 2 µm bins, 6.25 for 8 µm). Fixed and tested on fixtures. **Not verified on real Visium HD tables**: the archive's three Visium HD sets
(`hd_Human_Colon_Cancer`, `hd_Mouse_Kidney`, `hd_Human_Colon_Normal_P3`) hold only the spatial pictures and the Loupe
alignment, no positions or scale factors (`benchmarks/io_checks/hd_inspect.py`), so no HD bin could be placed on its
image. The Visium positions direction is the one the research repository measured on S-BSST1410 (0.63 to 0.82 µm
residual, `LungMAP_Histopathology/experiments/molecular_qc/qc_by_section.tsv`); it was not repeated here.

## Loupe Browser / Space Ranger alignment JSON

Keys read: `oligo` (a Visium bit string, or a base64 bit field for Visium HD), `transform` (3x3), `fiducials`,
`serialNumber`, `area`. On the three HD files the file carries `transform` with scale 0.2175 (a CytAssist image to
slide relationship, `cytAssistInfo.transformImages`), a `bin_level` and `spot_count`, and no per-bin pixel positions.
A Visium HD file is refused with a sentence that says to use the Space Ranger spatial folder, because its bins cannot
be placed without the bin table. The Visium reading (spot rows and columns joined to the positions file) is covered by
fixtures and by LungChat's tests, not by a real Loupe file in this round.

## Image files

| Case | Behaviour |
| --- | --- |
| Pixel size | OME `PhysicalSizeX/Y` (with unit), ImageJ metadata, Aperio `MPP`, TIFF resolution tags. A resolution of 72 or 96 dpi is a placeholder and is ignored (the HD slides report 96). |
| Non-square pixels | Refused with both sizes (`PixelSizeError`). |
| Missing pixel size | Refused by name: say `--he-um-per-px`. |
| 16-bit and float | 16-bit divides by 65535. Floats divide by 1 when every value is within 0 to 1, by 255 when within 0 to 255, else by their maximum; nothing is clipped before scaling. |
| RGBA | Flattened onto white. |
| Disagreement | Any two sources differing by more than 1 percent are listed in the summary with both values and sources. |

On the real slides here the OME size and the TIFF resolution tags agree to within 0.01 percent (for example
0.27382 and 0.27381 µm).

## Containers: AnnData and SpatialData (read on synthetic files only)

Both are read for positions only. The unit of the coordinates is never guessed silently: the run prints a line starting
`Coordinate unit:` that says which unit was used and why, and it is stored in the section's notes.

| File | What is read | Unit |
| --- | --- | --- |
| `*.h5ad` with `uns/spatial/<library>/scalefactors` (scanpy and squidpy Visium; recognised by the HDF5 signature, whatever the name; needs `pip install 'tissuetie[h5ad]'`) | `obsm/spatial` (x first, then y) as **full-resolution pixels of the Space Ranger image**, with the scale factors read through the same code as `scalefactors_json.json`; `obs` `array_row`, `array_col` and `in_tissue` give the lattice and the in-tissue spots. Platform Visium, or Visium HD when the scale factors state `bin_size_um` or the lattice step is 1. Several libraries: `--table LIBRARY`. | micrometres per pixel from `microns_per_pixel`, else the spot lattice; without either the read is refused |
| `*.h5ad` without those scale factors | `obsm/spatial`, first two columns. | Used as stated when `obsm/spatial` has a `unit` or `units` attribute naming micrometres; `--coordinate-um-per-px X` multiplies by X (1 for micrometres); otherwise micrometres are assumed only if the positions' range fits the image in micrometres, else the run stops and asks for the option. A stated pixel unit without a size is refused. |
| SpatialData `*.zarr` folder or `*.zarr.zip` (zarr v2 or v3; a zip with the store under a top folder is found) | `tables/<name>/obsm/spatial`. One table with spatial coordinates is used. Several: `--table NAME`, else the only one whose name says `cell` and not `nucle`, else the read is refused with the names. A `scale` transformation to `global` on the element the table annotates (`spatialdata_attrs.region`) is applied. | The unit the element's x and y axes state; if none, the same range rule and option as the second row. Other transformation types are not applied and are said so. |

Refused in one sentence: an `.h5ad` without `obsm/spatial` (names what `obsm` holds, says it cannot be placed on an image), an HDF5
file with no `obs`, `obsm` or `X`, an unreadable container (no listing of members), a zip with no `tables` folder.

## Names and compression accepted for Space Ranger and Visium HD files (synthetic files only)

Under the names a repository ships them with; nothing is renamed or unzipped first.

| File | Names accepted | Notes |
| --- | --- | --- |
| Positions | `tissue_positions.csv`, `tissue_positions_list.csv`, `tissue_positions.parquet`, each with or without `.gz`; any other `*tissue_positions*.csv`, `.csv.gz`, `.parquet` or `.parquet.gz` when it is the only one in the folder; a file named directly, whatever its name, when its first row is Space Ranger's header or six fields of the headerless list (barcode, in_tissue 0 or 1, four numbers) | The headerless list is recognised by content, with no `--platform`. `.gz` is a gzip of the whole file, parquet included. |
| Scale factors | `--scalefactors FILE` (`.json` or `.json.gz`); else `<prefix>scalefactors_json.json` or `.json.gz` where the prefix is what comes before `tissue_positions` in the positions file's name (`slide1_2um_scalefactors_json.json` beside `slide1_2um_tissue_positions.parquet.gz`), else `scalefactors_json.json`, else the only `*scalefactors_json.json` in the folder | Never a choice between several: with two candidates and no match, the bin size is asked for by `--scalefactors`. |
| Hires image | `<prefix>tissue_hires_image.png`, else `tissue_hires_image.png`, else the only `*tissue_hires_image.png` | Used as the reference image when `--reference` is not given. |
| Cell table | `cells.parquet`, `cells.csv.gz`, `cells.csv`, or any table with x and y (`x_centroid`, `x_um`), CSV or parquet, gzipped or not | |

When the image is smaller than the area the positions reach (a crop of the slide image), the run says so in one sentence and
names what is missing, the crop offset; no file in these layouts carries it and there is no option for it yet.

## Xenium folder, pixel size and the Explorer matrix (synthetic files only)

`experiment.xenium` is looked for in the folder given, the folder that holds the cells table, and the parent of each; its
`pixel_size` is the Xenium image's micrometres per pixel, and the run says where it was read. `--reference-um-per-px`
overrides it. This holds for a table recognised as Xenium and for a plain cell table found beside such a file.

When `--alignment` names an Explorer matrix the run always says it was read and what it implies: the matrix's scale times
the Xenium pixel size is the micrometres per H&E pixel the matrix was made on. If that differs by more than 1 percent from
the given image's pixel size (a pyramid resampled to 0.5 um, for example), the placement as the matrix gives it stays a
candidate and a second candidate, `explorer.alignment_file_rescaled`, is added: the same placement rescaled by the implied
over the declared pixel size, labelled as resting on the assumption that the image is a resampled copy of the one the matrix
was made on. Both are measured like any other candidate; neither is trusted. Without a Xenium pixel size the run says the
matrix was read but not used and what to give.

## Overlay picture

`tissuetie align` writes `sections/<section>/<layer>/overlay.jpg` in the project folder unless `--no-overlay` is given: the
layer's points under the kept transform (all of them, or a seeded sample of at most 20,000) drawn as green dots with a thin dark
outline on the image at most 2,000 pixels on its long side, a JPEG under 2 MB. When the project's `display_images` is false
(the data-use terms forbid showing the image) the background is the tissue mask and never the image.
The review app draws points in the colour set by `overlay.colour`, yellow by default (magenta vanishes on haematoxylin); the picture
above is independent of that setting.

## Visium HD folders as shipped, gzipped JSON, a rotated layer, 10x matrices (synthetic files shaped like the real ones)

- Gzipped JSON (`.json.gz`) is read wherever `.json` is: scale factors, Loupe alignment, a transform for `check`.
- A Space Ranger Visium HD output folder, its `binned_outputs` folder or one `square_*` folder (also `outs/binned_outputs`) is
  one command: the positions table and `scalefactors_json.json` of each `square_*/spatial` are found, and with several bin sizes
  the finest is used unless `--bin-size` names another; the run says which one and why. The same holds for a GEO folder that
  holds `slideN_<size>um_tissue_positions.parquet.gz` for several sizes. Two tables of the same size (two slides) are not
  guessed between: the file itself is asked for.
- The unit check for a table whose unit is not stated accepts a range that fits the image in micrometres in either axis order
  (5 percent slack) and says in the notes when it fitted transposed; orientation is left to the proposers. It stops when
  neither order fits.
- An HDF5 count matrix from Cell Ranger (`filtered_feature_bc_matrix.h5`, group `matrix`) is refused as a 10x count matrix
  with no positions, naming the spatial folder or a positions table as what to give.

## Pixel coordinates: one convention, settled on synthetic images

Every pixel coordinate TissueTie writes is in the **pixel-edge** convention: the origin is the top left corner of the top left
pixel of the image's level 0, x runs right and y down, an integer coordinate is the top left corner of a pixel, pixel `i` spans
`i` to `i + 1` and its centre is `i + 0.5`. Micrometres are the pixel coordinate times the pixel size. The same sentence is
written into `COORDINATE_CONVENTION` (`tissuetie.export`) and from there into the `coordinate_convention` of every transforms
JSON, of the GeoJSON file and of the AnnData `uns["tissuetie"]`, and into `pixel_convention` of the Explorer sidecar.

What decided it: `tests/test_pixel_convention.py` builds small images with one lit pixel. A lit pixel of a 0.75 µm image maps
through the written Explorer matrix to the lit pixel of a 0.25 µm image when centres are used (`i + 0.5` to `3i + 1.5`), and
the overlay draws a point given at a pixel's centre at that centre to within a quarter pixel. A real file cannot decide it
(the resolution of the offset scan is about 1 µm), so this is a convention of the code, checked on synthetic images only, and
Xenium Explorer's own convention is stated as not measured.

The Space Ranger hires image follows the same convention. Measured on the development Visium HD pair (hd_Human_Colon_Cancer_P1,
`benchmarks/calibration/hires_convention.py`): the full-resolution image
(58,791 by 71,106 px) area-reduced edge aligned to the shipped hires size (4,961 by 6,000 px, a factor of 0.08438 taken from the two
shapes because the set ships no scale factors file) differs from `tissue_hires_image.png` by 0.0008 to 0.010 hires pixels on three
tissue crops (phase correlation, upsample 20; an index-aligned reduction would show 0.458), so hires pixel `i` covers full-resolution
pixels `i / s` to `(i + 1) / s` and a `Reference` of `um_full / s` per pixel with origin 0 is right as the reader builds it
(`test_a_hires_image_reduced_edge_aligned_places_a_lit_block_at_its_edge_coordinate_through_the_reference`). What is not measured
here: the convention of the lung scorer's hand-made transforms (a constant 2.12 to 2.48 um on Zenodo-14620362 LC1 to LC5 equals
0.5 x (1 - scale factor) of a hires pixel, which is what an index-aligned reading of the same image would give), and which image
LC1 to LC5's transforms were made on. The positions are read as `pxl * um_full` without the half full-resolution pixel (0.5 x
`um_full`, 0.1 to 0.2 um) that the pixel-edge convention would add; `inputs.py` is not changed here.

## Exports (`tissuetie export --kind ...`)

Every kind is refused by name for a section whose tier is pending, and a section left out of an unnamed export is listed in
`NOT_EXPORTED.txt`. Nothing is written for a section whose molecular data is no longer where `project.json` says.

| Kind | File | What it holds |
| --- | --- | --- |
| `transforms` | `<section>_<layer>.json` | the record: matrix or warp, tier, residual, reasons, `coordinate_convention` |
| `explorer_csv` | `<section>_imagealignment.csv` and `.csv.json` | the 3x3 matrix, H&E pixels to Xenium pixels; the sidecar holds `pixel_convention`, both pixel sizes, tier, version |
| `anndata` | `<section>_<layer>.h5ad` | one section, no expression: `obs_names` the point ids, `obsm["spatial"]` level-0 pixels of the tissue image, `obsm["spatial_um"]` micrometres in the tissue image's frame, `obsm["spatial_layer"]` the layer's own frame, `obs["window_state"]`, `uns["spatial"][<section>]` with `images["hires"]` (long side at most 2,000 px) and `scalefactors` `tissue_hires_scalef` and `spot_diameter_fullres`, and `uns["tissuetie"]` (tier, residual, version, convention) |
| `spatialdata` | `<section>_<layer>.zarr` | one section: the image as `he` (level 0 and three downsampled levels, a scale to `tissue_um`; left out when the project's data-use terms forbid showing it), the layer's positions as `points` (`x`, `y`, `id`, `window_state`) and, for spots and bins, as `discs`, with the layer's own frame `layer_um`, the stored affine to `tissue_um`, and `attrs["tissuetie"]` (tier, residual, version, convention); a warp is applied to the positions and no `layer_um` system is written |
| `geojson` | `<section>_<layer>.geojson` | a FeatureCollection of Points in level-0 pixels of the tissue image, `id` and `window_state` per feature, a top-level `tissuetie` member with the tier and the convention |
| `summary` | `summary.tsv|csv|json` | one row per section |

AnnData needs the optional extra: `pip install 'tissuetie[anndata]'`, and the SpatialData object `pip install 'tissuetie[spatialdata]'`; without it the export says so and writes nothing.
The image is left out of the AnnData when the project's data-use terms forbid showing it, and `uns["tissuetie"]["image"]` says
so. The spot diameter is 55 µm for Visium and otherwise the median distance to the nearest neighbour. The AnnData and GeoJSON
files, and the SpatialData object (read back with spatialdata 0.7.3), were read back in tests on synthetic projects only; no real Visium or Xenium section was exported.

## `window_state` in `tissuetie apply`

`apply` adds a column `window_state` to a forward result, and a `window_state` block to the sidecar (column, values, counts,
window size, which sets the map lists, and what each value means). The value is the state of the 160 µm window the point's
tissue-image position falls in, as `measurement.json` recorded it:

| Value | Meaning |
| --- | --- |
| `measured` | the window was measured and gave a residual |
| `inconclusive` | the measurement could not decide in this window |
| `not_measurable` | the window had too little signal to measure |
| `outside` | the point is outside the image, or in a window of a listed set that the map does not hold |
| `not_listed` | the window belongs to a set (fit, select or report) that the map does not list, or the project has no map |

A point in a window of the fit or select set is `not_listed` until the measurement lists those sets. Not written for `--inverse`.

## The stored record: `transform.json`, `measurement.json`, revisions

A section's folder, `sections/<section>/<layer>/`, holds `transform.json` (the record), `measurement.json` (the measurement
map and everything the tier was computed from), `decision.json` (a person's decision, if any) and `overlay.jpg`. A pair
that was saved from the review app also holds `revision.json` and `revisions/<id>/`.

Fields of `transform.json`: `section`, `layer`, `unit`, `tier`, `residual_um` (the 90th percentile of the offset on the
report windows), `fitted_um`, `proposer`, `source` (`supplied` or `proposed`), `status`, `reasons`, `reason` (only on a
pending record), `has_residual_map`, `measurement_kind`, `limits`, `measured_at`, `tissuetie_version`, the placement
(`matrix`, and `warp` and `post` when it has them), `history` and `audit`.

**One codec for the placement.** A point of the layer, in micrometres, goes through three steps in this order: the base
matrix, then the warp, then the post matrix.

| Field | Shape | What it does |
| --- | --- | --- |
| `matrix` | two rows of three | the affine from the layer's micrometres to the tissue image's micrometres; for a warped record, the base the warp was fitted on |
| `warp` | a thin-plate displacement field in the image's frame | added after the base matrix; absent when the record has no warp |
| `post` | two rows of three | applied last; present only on a warped record that a nudge, flip or rotation changed afterwards |

A record without a warp never carries `post`: the correction is folded into `matrix`. `frames.record_from_doc` reads a stored
document into a record and `frames.doc_fields` writes a record into the fields above; the command line, `apply`, every export,
the review server's preview and save and `project.record_from_doc` all go through these two functions, so a preview, a save and
an applied table place a point in the same spot. Documents written before `post` existed, with a matrix only or a matrix and a
warp, read as before; a two-row matrix is read as the affine with the bottom row `0 0 1`.

**Revisions.** `tissuetie align`, and a re-run from the review app, write the two files in the section's folder and remove
`revision.json` and `revisions/` if an earlier save left them. A save in the review app writes the new transform and its measurement map into a new
folder `revisions/<UTC time>-<six hex digits>/` (each file staged and renamed into place), then switches the one manifest
`revision.json` (`{"revision": <id>, "at": <time>}`) to it, so a save that stops half way leaves the previous revision the one
that is read. After the switch the two files in the section's folder are replaced by copies of the new revision's, for readers
that open them by name; the last three revisions are kept. A reader that wants the current record asks `project.pair_files`,
which returns the revision the manifest names, or the two plain files when there is no manifest.

**Reasons.** `reasons` is a list of `{"code", "text"}`. A tiered record carries no `pending` or `proposed_unverified` code and no
`reason`; a pending record carries `pending` first and a `reason` sentence. Codes: `pending`, `proposed_unverified` (the
best-ranked placement is offered for review and is not verified), `caution` (a footprint, coverage or on-tissue check of the
image-keypoint route fired), `region_level`, `marginal` (the residual interval reaches past the nucleus limit), `large_warp`,
`checks_disagree` (a supplied alignment and the kept one disagree by more than the tissue limit), `not_measured`,
`footprint_conflict` (the layer's footprint does not match the tissue in the image) and `scale_conflict` (the scale the placement
implies is more than 5 percent from the declared pixel size and `--pixel-size-confirmed` was not given). A conflict code makes
the record pending however small the measured error, and the code travels through export, the summary and the review app
unchanged.

**The tier is the stored one.** `region_level` is a tier a record stores, and the measurement gives it only to a layer whose unit is `regions` (the command
line offers no such unit); a pending
record is never read as region level from its residual, whatever it holds, and is refused by every export. A section above the tissue limit is
pending, not region level.

**`pixel_size_confirmed`.** `project.json` keeps, for each pair, whether `--pixel-size-confirmed` was given (`false` by
default). The image-keypoint route compares the scale a placement implies with the declared pixel sizes: more than 1 percent
away sets a flag in `implied_frame`, more than 5 percent away refuses the placement (`scale_conflict`) unless the option was
given, in which case `implied_frame.confirmed` is true and the placement is measured like any other. Use the option only when
the declared pixel sizes have been checked.

## project.json

Beside each pair's resolved absolute paths (`tissue_image`, `molecular`, `reference_image`, `alignment_file`,
`scalefactors_file`) the project keeps the path as it was given (`tissue_image_given` and so on). A reader tries the resolved
path, then the given one, and so finds files that moved with the project or were given relative to a folder that still exists.
`layer_um_per_px` is the micrometres per pixel of a pixel layer (Visium, Visium HD, or the value given with
`--coordinate-um-per-px`) and is absent for a layer already in micrometres; `apply` takes a table's pixel size from it when
the source is no longer there. `PROJECT/project.json` and `PROJECT/summary.tsv` are written under one lock (`.project.json.lock`) and replaced
atomically, so two `align` runs into one folder both end up in it. The lock is advisory (`fcntl`): processes on one machine
are safe, a network file system that does not honour `flock` is not covered.

