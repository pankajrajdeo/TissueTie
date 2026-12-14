# Running the benchmark code

This repository holds the code that ran the benchmark, not its results. The paper that reports them is in preparation.
This page says what the folders hold, how the job scripts are made and run, and what you need to bring: the data, the other
tools and a cluster of your own. `benchmarks/DESIGN.md` states what is measured and how.

## What the folders hold

| Folder or file | Holds |
| --- | --- |
| `benchmarks/DESIGN.md`, `benchmarks/README.md` | what is measured, the tasks and metrics, the comparators; and how the folders fit together |
| `benchmarks/DATA_SOURCES.tsv`, `benchmarks/PROVENANCE_AUDIT.md`, `benchmarks/provenance/` | one row per dataset: source page, acquisition URL, file names, licence statement, how it was checked and what may be published |
| `benchmarks/fetch/` | the fetch code (`fetch.py`, `fetch_tar.py`, `fetch_hd_matrix.py`), the lists of what to fetch (`manifest.tsv`, `held.tsv`) and the fetch jobs in `jobs/` |
| `benchmarks/comparators/` | the all-tool comparison: `common/` (the runner, the preparation of each set, the scorer and the reports), `tools/` (one adapter per tool), `lists/` (the section lists a run reads), `env/` (how the tool environments are made) and the scripts that write and submit jobs |
| `benchmarks/components/` | the evaluation of learned components (detectors, matchers, refinement) against the classical core; see its `README.md` |
| `benchmarks/calibration/` | the scripts that calibrate the measurement (thresholds, null rates) and the guard scripts; `docs/MEASUREMENT.md` says what each decided |
| `benchmarks/validation/` | experiments V1 to V9: whether the verification recognises a wrong placement (V1), scorer controls on real nuclear configurations (V2), what a wrong placement costs downstream (V3), which component does what (V4), a known-answer check of the comparators (V5), the sections that were not seen during development (V6), `tissuetie check` on other tools' placements (V7), a landmark check by two blinded readers (V8) and extended sampling of the scorer (V9) |
| `benchmarks/sets/lung/` | the lung sections that serve as a guard for the tool: the section table, the runner and its jobs |
| `benchmarks/io_checks/`, `benchmarks/review_experiments/` | checks of the file readers on real vendor folders, and experiments on the measurement (statistic, null, partial coverage, key points, robustness, alternatives, held-out windows) |

## How the job scripts are made and run

The jobs were written for one LSF cluster: queue, cores and memory in `#BSUB` lines, and absolute paths for the work folders
and logs. Most job files are not stored. They are written by scripts from lists and settings that are stored:

- `benchmarks/comparators/mkjob.sh NAME VENV MEM WALL CMD [ARRAY]` writes `jobs/NAME.bsub`, one job or a job array.
- `benchmarks/comparators/mkrun.sh TOOL SETTING SET WALL [PLANTED PAR START]` builds the command that runs one tool on one
  list of `lists/` and calls `mkjob.sh`. `mk_hdb_jobs.sh SET` does that for every line of `hdb_specs.txt`.
- `benchmarks/comparators/final_run.sh --wheel WHEEL --sha256 HEX [--dry-run] [--hd-lockbox]` refuses to start unless the
  wheel matches its SHA-256, then writes every job of a run from `xen_specs.txt`, `set2_specs.txt`, `hdb_specs.txt`,
  `planted_specs.txt` and the lists. `--dry-run` writes the jobs into a temporary folder, lists them and submits nothing.
- `benchmarks/components/mkjob.sh NAME ENV QUEUE MEM WALL CMD [ARRAY]` writes the jobs of the component evaluation; its
  `README.md` gives the order in which they run.
- `submit.sh`, `submit_many.sh`, `push.sh` and `pull.sh` copy files to the cluster and submit jobs through a helper of the
  authors that is not in this repository. Replace those calls with your own copy and `bsub` commands.

The job files that are stored were written by hand because each does something once: building environments
(`benchmarks/components/jobs/setup_*.bsub`), preparing inputs (`prep_*.bsub`) and probing a node (`probe_*.bsub`), fetching
data (`benchmarks/fetch/jobs/`), checking the readers (`benchmarks/io_checks/`), the lung runner
(`benchmarks/sets/lung/jobs/`, whose `__JOB__` is filled in by `submit.sh`) and a few of the validation experiments
(`benchmarks/validation/*.bsub`). The `v*_stage.sh` and `v*_wait.sh` scripts of `benchmarks/validation/` stage the cluster work of
each validation experiment and wait for it, and `v*_tables.py` writes its tables from the run folders. The scripts write
their tables into a `results` folder at the top of the repository, which this copy does not hold; create it before you run them.

## Before you run anything

- Replace the placeholders. The release replaces the authors' site names and paths by `<work>`, `<benchmark_archive>`, `<home>`
  and `<projects>` (the folder that holds the authors' repositories). Put your own folders and your scheduler's options in
  their place.
- The data come from `benchmarks/DATA_SOURCES.tsv`: 41 rows, each with the source page, the acquisition URL, the file names, the
  licence statement and how it was checked. `benchmarks/fetch/` holds the fetch code and the lists. You download the data
  yourself from those sources.
- The licence decides what may be redistributed. `may_publish_pixels_and_derived_files` is `no` for 14 of the 41 datasets.
  No image or derived array of these is in the repository. The audit behind the column is `benchmarks/PROVENANCE_AUDIT.md`,
  and the licence texts are summarised in `docs/DATA_LICENCES.md`.
- The other tools run through the adapters in `benchmarks/comparators/tools/`. You install each tool yourself, in its own
  environment: `benchmarks/comparators/env/setup.sh TOOL` shows how the authors did, and `benchmarks/components/env/versions.txt`
  lists the versions of the component environments.
- Each script names the dataset sections and the lists it reads. Run them in the order that the scripts and the folder's
  `README.md` give.

## What this repository does not hold

- The results. They are in the paper, which is in preparation.
- The raw run folders of the other tools and of TissueTie (images, matrices, per-tool outputs). They are large, and many hold
  pictures or derived files of datasets whose licence does not allow redistribution.
- The 14 datasets above whose pixels and derived files may not be redistributed. You can fetch them from the source pages and
  run the code on them.
- The cluster. Wall time and memory depend on the nodes.
- Experiment V8, the landmark check by two blinded readers: the code is here, the reader files and their scoring are not.
- The commit history. This repository starts from a single commit made from the development repository, and each later change is
  one commit made the same way. The tag `v0.1.0` holds the package source that was benchmarked and is archived at
  https://doi.org/10.5281/zenodo.25199795.
- The hand-made lung placements that the lung guard compares against. They were made in a separate project.
