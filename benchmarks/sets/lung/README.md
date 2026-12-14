# Lung training-side sections: does one plain command reproduce the hand-made placements?

The earlier work in `LungMAP_Histopathology` aligned 75 training-side lung sections with one script per dataset
(`experiments/molecular_qc/`, `docs/ALIGNMENT.md`, records in `experiments/molecular_qc/transforms/`). This folder runs
the packaged tool on the same sections with one `tissuetie align` command each (a pilot, then every row), measures the hand-made transform with
`tissuetie check` on the same inputs, and compares the two placements in micrometres. It also lists every place where
the plain command did not work.

## What is here

| File | What it is |
| --- | --- |
| `sections.tsv` | one row per training-side section (89 rows: 75 hand-aligned, 14 GSE312053 libraries with no coordinates): set, section, platform, pairing, the molecular input and how to extract it from its archive (`extract`), the image (the pyramid), reference image, vendor alignment file, declared pixel sizes, the hand-made transform file, its tier and stated residual and what that residual measures, the exact `tissuetie align` and `tissuetie check` command, memory and wall request |
| `make_sections.py` | builds `sections.tsv` from the research repository's `qc_by_section.tsv`, `slides.tsv` and `transforms/`; prints the rows by set and the sections skipped as not training-side |
| `run_section.py` | runs one row: extract into scratch, one `tissuetie align`, one `tissuetie check` of the hand-made transform, the comparison, an overlay picture, one result file per row |
| `jobs/section.bsub`, `submit.sh`, `push.sh` | one LSF job per row (job names `tt_lung_*`); `push.sh` copies this folder to the cluster, `submit.sh ROW [VARIANT] [FLAGS]` submits |
| `jobs/env_pkg.bsub`, `jobs/diag.bsub` | build `venvs/tt_pkg_<commit>` (plus `h5py`) from `lung_proof/wheel_<commit>/`, run with `TT_COMMIT=<commit>`; the diagnostic job |
| `summarize.py` | collects the result files into one summary table |
| `drive.sh LIST [MAXJOBS]` | submits the lines `ROW VARIANT FLAGS` of a list file, keeping at most MAXJOBS `tt_lung_` jobs queued or running |
| `diag_windows.py`, `submit_diag.sh` | per-window layer points and detected image nuclei for a section's final record, and the full record of the hand-made transform's check, written beside the run |

## Rules the runner follows

- Training-side sections only. The table holds rows with registry split `train`, or `unassigned` for the four datasets whose
  subjects the registry has not split (Zenodo-14620362, GSE288758, GSE288479, STHELAR) and the one E-MTAB-11265 section the
  registry lists as `unassigned`. Held-out, test, replication and unmatched sections are not rows; `make_sections.py` counts
  them (47 skipped: S-BSST1410 5, E-MTAB-11640 6, E-MTAB-11265 3, GSE288607 1, GSE250346 32). For GSE250346 the two combined-run
  samples use the id-filtered tables the earlier agent left; the combined archive is never opened.
- Inputs are prepared as a user would: members extracted from the archive, a gzip file gunzipped, nothing else. Large files that
  can be read in place are linked. Nothing is renamed unless the variant is `--rename`, which is recorded as a workaround; `--gunzip` gunzips the small files marked `gunzip_if_needed` (scale factors), also a recorded workaround.
- The align command carries no option that encodes the answer: no starting transform from the hand-made result. A vendor
  alignment file that ships with the data is passed with `--alignment`; `--pairing` is passed for Visium (same section) and
  for the adjacent-section Xenium. Variants drop an option (`--drop alignment,pairing,reference`) or add a user's fix
  (`--extra '...'`, `--rename`, `--prep sthelar_table`); every variant is a separate result folder and says what it changed.
- The hand-made transform is written for `tissuetie check` as the six numbers `a,b,tx,c,d,ty` (layer micrometres to image
  micrometres): for Visium `pyramid_um = pixel_size * M @ [x_um / layer_um_per_px, y_um / layer_um_per_px, 1]` with the pixel
  size and layer scale the tool itself reads; for Xenium the layer is already in micrometres.
- Comparison: up to 20,000 layer points (a fixed seeded sample, seed 0) are mapped through the tool's transform and through
  the hand-made transform into the image frame. The result reports the median, 90th percentile and maximum distance, and the
  difference in rotation, scale and mirror state. `same_placement` is true when the 90th percentile distance is within
  `max(5 um, 2 x the hand-made stated residual)` and the mirror state agrees. The stated residual and what it measures differ
  by case (column `handmade_residual_basis`); for GSE250346 it is the p90 of matched nucleus distances, which is capped by the
  8 um gate, so its limit is loose.
- The tool writes no overlay picture at this commit, so `run_section.py` draws one (cyan: the tool's placement, orange rings:
  the hand-made placement, up to 2,500 points).

## Rerun a section

```
./push.sh                                         # copy this folder to <work>/lung_proof/code/lung
# TT_COMMIT (default 30185ac) names the wheel and environment; results go to lung_proof/results_<commit>/
./submit.sh S-BSST1410/V10T03-279-B1 main         # job tt_lung_S-BSST1410_V10T03-279-B1_main
./submit.sh Zenodo-14620362/LC1 novendor "--drop alignment"
bmi get <work>/lung_proof/results_30185ac/. RESULTS_DIR/
python3 summarize.py RESULTS_DIR RESULTS_DIR/summary.tsv
```

`push.sh` and `submit.sh` use the controller in `LungMAP_Histopathology/deploy/cluster/bmi` (VPN, credentials in its own
`env.local`, never printed). Everything runs under `<work>/lung_proof/` (scratch is deleted after each
run), in the environment built from the wheel that `TT_COMMIT` names. Rebuild that wheel from the commit: `git archive COMMIT | tar -x -C DIR`, `python -m build --wheel --no-isolation`, copy to
`lung_proof/wheel_<commit>/`, record the SHA-256 and the commit in `lung_proof/wheel_<commit>/PROVENANCE.txt`, run `jobs/env_pkg.bsub` with `TT_COMMIT=<commit>`.

## What this does not show

The hand-made transforms are not ground truth: they were measured by the earlier work's own detectors and thresholds. Agreement
between the two placements shows that the tool reaches the same place; it does not show either is right, and for the adjacent
section and the supplied-frame Xenium cases the hand-made residual is itself loose.

## The `subject` column

The column holds an identifier published with each public dataset, or a placeholder that names no person. Read from the
registry of the research repository that made the table (`data/registry/subjects.tsv`, whose evidence column names the
source) and checked against the dataset listings it was read from:

| Sets | Rows | Source of the value |
| --- | --- | --- |
| S-BSST1410 (IPF_1, HC_3 and others), E-MTAB-11640 (A42, A48, A50, A61), E-MTAB-11265 (HDBR15413 and others) | 20, 14, 9 | the `individual` or `subject` field of the sample title in the BioStudies / ArrayExpress record |
| GSE250346 (THD0008, VUHD069, VUILD102 and others), GSE288607 (SARH14, SARH21) | 13, 2 | the sample name in the GEO file names and sample titles of the series |
| GSE288479 (SMC19) | 1 | the sample name in the GEO file names of the series (`SMC19_Visium`) |
| GSE315411 (TMA_17_specimens), GSE297945 (TMA_17_donors) | 5, 2 | a group label for a tissue microarray slide; it names no person |
| Zenodo-14620362, GSE288758, STHELAR (`unknown`), GSE312053 (empty) | 5, 2, 2, 14 | a placeholder: the source maps no slide to a subject |

No value is a donor identifier taken from the laboratory's own records. The column holds no age, sex or diagnosis.

