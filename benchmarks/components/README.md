# Component evaluation

Which learned models make the alignment measurably better than the classical core, on real sections. Everything runs as LSF jobs named `tt_models_*` on the authors' cluster; the decisions are in `docs/MODELS.md`.

## Inputs (all already on the archive, nothing fetched)

- GSE250346: the 11 train-side samples with transforms (`sections.py: GSE250346_TRAIN`); every other sample is skipped by name.
- GSE297945: 2 slides (H&E on an adjacent section; the independent answer is the tissue-level transform).
- Controls: 3 sections of S-BSST1410 (authors' alignment JSON) and 3 of Zenodo-14620362 (Loupe JSON).
- Truth for planted transforms is the adopted transform of each section (`datasets/<id>/alignment/<section>.json`); `prep_visium.py` checks that the adopted placement reproduces the stored distance to the independent answer.

## Environments

`env/setup_envs.sh` (torch, tf, caches, weights), `env/setup_histoalign.sh`, `env/setup_tf_extras.sh`; activation scripts `env/activate_torch.sh`, `env/activate_tf.sh`; versions in `env/versions.txt`. Cellpose 3 (`nuclei` model) is a separate target directory on `PYTHONPATH`. Torch jobs need `gpu-a100`: the torch build has no kernels for the Blackwell nodes.

## Run order

```
./push.sh                                   # ships this folder to <work>/code
./submit.sh prep_xenium ; ./submit.sh prep_visium            # derived inputs under work/<set>/<section>/
./submit.sh dets                            # detectors on 20 windows of 1 mm per sample (gpu-a100, 3 environments)
./submit.sh ws_adaptive                     # whole-slide detections for the point-set matcher
./submit.sh histoalign                      # histoalign as shipped, and with refinement disabled
python score_detectors.py OUT.tsv           # nucleus residual per detector (cluster, CPU)
python run_ladder.py DS SECTION DETS SHIFTS # classical refinement steps, fit on one checkerboard half, read on the other
python score_frames.py OUT.tsv              # candidate frames (adopted, histoalign, stress shifts) per detector
bash run_matchers_gpu.sh MATCHER...         # planted transforms, one jsonl per matcher
python run_planted.py MATCHER ; python run_pointset.py DET SETS ; python run_null.py MATCHER
python summarize_planted.py RAW_DIR OUT_PREFIX
bash run_pharaoh.sh DS SECTION              # PHARAOH 5.0 headless on 1.7 um/px OME-TIFFs written by prep_pharaoh.py (comparison only)
python frame_agreement.py OUT.tsv           # distance of the histoalign and PHARAOH frames from the adopted frame
python overlay.py nuclei DS SECTION DET WINDOW ; python overlay.py blend DS SECTION [MATCHER PLANTED]
python report_components.py RAW_DIR OUT_DIR   # raw copies of work/ -> the TSV files of the evaluation
```

`mkjob.sh NAME ENV QUEUE MEM WALL CMD [ARRAY]` writes a job file into `jobs/`.

## Conventions

Coordinates are micrometres with the pixel corner as origin. A planted transform is a flip, quarter turn, 7 degree rotation, scale 1.02, offsets of 50 and 500 um, or a combination, applied to the molecular-side image about its centre; the error is the distance at the centre and the four corners between the recovered and the adopted frame. Success is a maximum error under 10, 25 or 100 um. Orientation search covers the 8 dihedral variants for every matcher that is not rotation invariant.
