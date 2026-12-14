# Moving the alignment library out of LungChat

Written 10 December 2026 before any code moved, kept true to what was done. There is one copy of the alignment code:
this package. LungChat imports it. The moved code imports nothing from `lungchat` and names no lab, dataset or organ.

LungChat commits the code came from: `ebbb4a52`, `fa78729d`, `d2cc755c` (paths below are under
`LungChat/src/lungchat/`). The package is `src/tissuetie/`.

## What moved, and where it went

| LungChat module | Now | Imports from LungChat before | What it was imported by in LungChat |
| --- | --- | --- | --- |
| `store/transforms.py` | `transforms.py` | none | `store/__init__.py`, `store/tissue.py` (`guard`), the proposers, `ingest/histology/{align,keypoints,frames,correct,align_command,pipeline,join,grid_counts,nucleus_label_checks}`, `ingest/spatial/links.py`, `ingest/console/{alignment_api,slides}`, `agents/histopath_agent/engine/atlas.py` |
| `ingest/histology/frames.py` | `frames.py` | `store.files` (`locked`, `staged`), `store.transforms` | `align`, `correct`, `console/alignment_api` |
| `ingest/histology/tissue.py` | `tissue.py` | none (lazy `features_simple.hed`) | `onboard`, `tiling`, `pipeline`, `align`, `correct`, `align_command`, `console/alignment_api`, `propose/*` |
| `ingest/histology/pyramid.py` | `pyramid.py` | none | `onboard`, `tiling`, `neighbourhood`, `nuclei`, `region_features`, `encoders`, `fetch`, `writeup`, `pipeline`, `correct`, `align_command`, `console/{alignment_api,slides}`, `api/histology_service.py`, `agents/histopath_agent/engine/render.py` |
| `ingest/histology/features_simple.py` (`hed`, the HED constants, `FeatureSettings`) | `stain.py` | none | `tissue` (lazy), `propose/*`, `align`, `encoders`, `onboard`, `pipeline` |
| `ingest/histology/keypoints.py` | `keypoints.py` | `store.transforms` | `propose/run` |
| `ingest/histology/align.py` (measurement, tiers, search, `qc_image`, `AlignmentRefused`) | `align.py` | `store.transforms`, `features_simple`, `fetch.fill` | `propose/run`, `correct`, `align_command`, `pipeline`, `console/alignment_api` |
| `ingest/histology/propose/{base,geometry,footprint,nucleus_density,warp,readers,image_features,elastic,pieces,run,entry}.py` | `propose/` | `store.transforms`, `statistics.settings.Settings` (entry) | `align`, `join` (`geometry.occupancy`), `pipeline`, `align_command`, `console/slides` |
| `ingest/histology/propose/supplied.py` | `propose/supplied.py`, split at the seam below | `fetch.fill`, a dataset description | `pipeline`, `align_command`, `console/slides` |
| `statistics/settings.py` (`nucleus_residual_um`, `tissue_residual_um`) | `settings.py` (`Settings`) | | `align`, `propose/run`, `console/alignment_api` |
| `ingest/histology/align_command.py` (`_plain`, the per-section JSON and Explorer CSV writing of `export_frames`) | `export.py` | | |
| (new) | `cli.py`, `files.py`, `pyramid.PlainImage` and `open_plain` | | |

Tests that moved: the synthetic-pair search tests, the reader fixtures, the keypoint and shuffled-reference tests, the
warp, frames and transform tests, and the null tests, with `tests/synthetic_histology.py` and
`tests/synthetic_registration.py` cut to what they need.

## What stays in LungChat, and why

| Module | Why it stays |
| --- | --- |
| `ingest/histology/align.py` (now only `frames_path`, `layer_transform`, `supplied_inputs`) | They read a LungChat dataset description (a layer's `alignment` block, a section's row, `fetch.fill` templates) and turn it into plain arguments for the package |
| `ingest/histology/correct.py` | `preview`, `save_correction` and `histology-correct` work on a description, the tissue store and the deployment's settings |
| `ingest/histology/align_command.py` (`align`, `align-export`) | They select layers and sections from a description, read the store and write the store, the manifest and the writer lock; the per-section file writing is the package's `export` |
| `ingest/histology/pipeline.py`, `join.py`, `onboard.py`, `tiling.py`, `features_simple.py` (tile features) | Onboarding, joining and tile features of LungChat's pipeline |
| `ingest/console/{alignment_api,slides,routes,jobs,commands}.py` | The console is LungChat's operator tool over its store, its descriptions and its job machinery |
| `store/tissue.py` | The store |

## The seams

Each is a place where the moved code reached for LungChat. The package side is plain arguments or a small interface.

1. **Transform record.** `store/transforms.py` is self-contained, so it moves whole. The store keeps using it through
   `tissuetie.transforms` (`guard`, `has_transform`, `apply_transform`).
2. **Settings.** The package takes a `tissuetie.settings.Settings` (`nucleus_residual_um` 3, `tissue_residual_um` 28),
   which has the same defaults. Anything with those two attributes works, so LungChat passes its own `Settings`.
3. **Frames file writing.** `frames.save_entry` took `store.files.locked` and `staged`; `tissuetie.files` holds the
   same two functions and LungChat's `store.files` imports them from it.
4. **Haematoxylin channel and nucleus settings.** `features_simple.hed` and `FeatureSettings` moved to `stain.py`;
   LungChat's `features_simple.py` keeps the tile features and imports them from there.
5. **Supplied files.** `supplied.load(description, layer, section, ...)` resolved path templates against a description.
   The package function is `supplied.load(files, he_um_per_px)` and takes `supplied.Files`, a dataclass of
   already-resolved paths and the reference pixel size and kind. LungChat's `align.supplied_inputs(description, layer,
   section, he_um_per_px)` resolves the templates (`fetch.fill`) and calls it.
6. **Where a section's starting transform comes from.** `layer_transform` and `frames_path` (the frames file named by a
   layer, per section name) stay in LungChat. The package's `search` and `run` take the start record as an argument.
7. **Image reading.** `pyramid.Pyramid` reads an OME-TIFF or zarr pyramid as it did. `pyramid.PlainImage` offers the
   same reads (`read`, `read_um`, `at_resolution`, `level`, `level_for`) over one image held in memory, from any file
   tifffile, PIL or OpenCV reads; `open_plain(path, um_per_px)` makes it. The proposers only use that interface.
8. **Export.** The Explorer CSV and the per-section JSON are written by `export.py` from a record and two pixel
   sizes; LungChat's `export_frames` chooses the sections from the store and calls it.
9. **Command line.** `tissuetie align` and `tissuetie export` are `argparse` programs over `propose.entry.align` and
   `export`; click is not a dependency of the package.
10. **Held-out subjects, display policy, data-use terms.** These are LungChat's. The package has `qc_image(display=)`
    and writes whatever it is asked to; the caller decides whether an image may be shown.

## Dependencies of the package

Core: numpy, scipy, pandas, pillow, tifffile, zarr, imagecodecs, pydantic, pyyaml and opencv-python-headless (pinned
as LungChat pins them). Extra `elastic`: itk-elastix 0.21.0. Nothing imports `lungchat`; a test fails if it does.

## Status

Done on 10 December 2026 (nothing pushed).

- Moved: every module in the map above, with its tests (`tests/test_alignment_*.py`, `test_independence.py`). The
  package imports nothing from `lungchat`, and the tests run with `PYTHONPATH` unset.
- Added in the package beyond the move: `PlainImage` and `open_plain` (PNG, JPEG, plain TIFF), `inputs.py` (Space
  Ranger folder or positions file, Xenium folder, plain spot or cell table), `project.py` (the project folder),
  `workflow.py` (one function that the command line and the server both call), `config.py` (`tissuetie.toml`),
  `cli.py` and `serve/` (the local server for `docs/API.md`).
- LungChat now depends on `tissuetie` and deletes the moved files: `ingest/histology/{frames,tissue,pyramid,keypoints}.py`,
  `ingest/histology/propose/` and `store/transforms.py`. What stays are the adapters named above. `store/files.py`
  re-exports the package's `locked` and `staged`; `store/__init__.py` re-exports `apply_transform`.
- Two things moved that this map did not list at first: `alignment_payload` (the stored-record form of an outcome) to
  `export.py`, and `AlignmentRefused` to `align.py`.
- What still duplicates package code in LungChat: nothing that computes. The console's alignment routes
  (`ingest/console/alignment_api.py`, `slides.py`) keep their own HTTP shapes, which differ from `docs/API.md`
  (datasets and review files instead of projects and decisions); they call the package's `frames.Correction`,
  `frames.corrected`, `align.measure` and the tile reads, but they are not the package's handlers.
- Not done: `methods.proposers` does not reorder the pipeline; `spatialdata` and `slides` extras are not added; the
  server has not been run against the review app's browser tests.
