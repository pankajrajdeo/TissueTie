# Projects: what a run writes, review, reproducibility and the audit trail

## How a run is organised

1. **Propose.** A candidate transform comes from a supplied alignment file, from matching features between two
   images, from the layer's footprint against the tissue outline, or from a non-rigid refinement.
2. **Measure.** Every candidate, supplied ones included, is scored on windows not used to choose the fit.
3. **Decide.** A section that passes is accepted with no person involved. The rest go to a review queue.
4. **Review.** In a browser, a person sees the overlay and what was tried, and can correct it with the score updating.

Only the transform is written by default: no warped or resampled image, so a project stays small (other tools'
registered output can be ten times the slide's size).

A pending section is never exported as a transform. A section whose stored tier is region level is exported with
`__region_only` in the file name and its tier inside the file. A person's decision is stored beside the measured tier and never changes it.

## Reproducibility and the audit trail

`tissuetie --threads 1 align ...` is the reproducible setting: two runs with the same inputs, the same `--seed` and
`--threads 1` gave identical matrices in the test suite. The default thread count is what the machine grants (the
scheduler variables `LSB_DJOB_NUMPROC`, `SLURM_CPUS_PER_TASK`, `NSLOTS`, `PBS_NP`, process affinity, cgroup quota), not
its core count; `TISSUETIE_THREADS` or `--threads` overrides it. OpenCV's macOS build ignores the cap.

`project.json` and every `transform.json` record the SHA-256 of each input file (a file over 2 GB, `--hash-limit-gb`,
gets its size, modification time and the SHA-256 of its first and last 64 MB, labelled partial; `--hash full` hashes
the whole file), the package and dependency versions, the seed, the settings in force, the thread count and the command
line. A re-run or a manual correction appends an entry to the section's `history` with who, when and why (`--why`, or the
`why` of a save in the review app); earlier entries and a replaced review decision stay readable.

Before you share a project folder: `project.json` and every `transform.json` record the operating-system user name of the
person who ran the command (`by`, in the history and in the audit runs) and the absolute paths of the input files and the
command line as typed, which often hold a user name or a home folder. `tissuetie align --by NAME` stores NAME instead of the
user name; it does not change the paths or the command line. A decision or a correction made in the review app records the
operating-system user name.

## What `align` writes

`align` writes the project folder:

| File | Holds |
| --- | --- |
| `PROJECT/project.json`, `PROJECT/summary.tsv` | the inputs with their SHA-256, the settings, and one row per section with its tier and error |
| `PROJECT/sections/<section>/<layer>/transform.json` | the transform, the measured error, the tier or the reasons for `pending`, and the history |
| `PROJECT/sections/<section>/<layer>/measurement.json` | the windows the number came from, each `measured`, `inconclusive` or `not_measurable` |
| `PROJECT/sections/<section>/<layer>/overlay.jpg` | the layer's points over the image (`--no-overlay` skips it) |

## The quality report

`tissuetie align` and `tissuetie check` take `--report FILE.html`, and `tissuetie export PROJECT --kind report` writes
`PROJECT/exports/report.html` for an existing project (`--section` chooses sections, `--out` the folder). It is one UTF-8 HTML
file with no network reference and no external asset, which opens from disk, prints, and follows the system's light or dark
setting. It is not written unless asked for. Each section is one block, and every number in it is read from the record the run
wrote (`transform.json` and `measurement.json`), never recomputed:

- the section and layer, the tier as a chip with its shape (circle `nucleus_verified`, square `tissue_verified`, triangle `pending`)
  and the verdict line the command prints;
- the reported error, the share of the section measured (the covered share) and the largest unread share, each with its limit
  and a plain pass or not;
- a map of the windows on their layout: each window coloured by state (measured within the nucleus limit, within the tissue
  limit, beyond, inconclusive, not measurable), its role (fit, select, report) as its outline, a scale bar, and its offset when
  hovered or focused;
- the overlay picture that `align` wrote, embedded, or a line saying there is none (`check` writes none);
- the reasons for a section that is `pending` and the `Next:` lines;
- what was checked: the transform's source, the input files with their SHA-256 as stored, the settings that differ from the
  defaults, the package version, and that a tier covers the tissue that could be read.

The report shows file names, not paths, and not the operating-system user name. A report from `check` has no stored project
behind it: its numbers are those of that one measurement, and its SHA-256 values are computed when it is written.

Under the verdict `align` prints a `Next:` line for each thing you can do to improve a result that is not verified or could
reach a higher tier. The tiers and what each permits are in [`TIERS.md`](TIERS.md).
