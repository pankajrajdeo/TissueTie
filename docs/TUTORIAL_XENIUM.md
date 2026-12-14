# Tutorial: a public Xenium section, end to end

**Run on 14 December 2026 on the authors' cluster, CPU only (8 cores, 32 GB requested), in one LSF job (2341248, 15:27:06 to 15:35:28, 8 min 22 s), with tissuetie 0.2.0.dev0 built from commit `84997be` (wheel SHA-256 `1ffe2bca184e0d087f0e5be639847ab6fc939b6097c5c641e8c68bad0ffbdec4`, Python 3.12.3).** The output blocks below are what each command printed, with its exit code, wall time and peak memory (the maximum resident set size that `/usr/bin/time -v` reported). The download step was not run: the files were already on the cluster, with the sizes given in section 1, and were reached through symbolic links in the working folder, so the paths the tool prints are the real locations. The SpatialData step was not run: the environment does not have `spatialdata`. The synthetic sample of [`TUTORIAL.md`](TUTORIAL.md) is the page whose output is checked by the test suite; this page uses real data and is checked by hand.

The tier and error this run reports are a tutorial example on `cervix_5k`, a development section, and are not benchmark evidence.

The data is the 10x Genomics dataset *Xenium Prime 5K human cervical cancer FFPE* (`Xenium_Prime_Cervical_Cancer_FFPE`), a
single section whose Xenium output and H&E image come from the same tissue. It is licensed CC BY 4.0
(<https://creativecommons.org/licenses/by/4.0/>), which `benchmarks/DATA_SOURCES.tsv` records for the row `cervix_5k` with
"may publish pixels and derived files: yes". If you publish a picture made from it, credit 10x Genomics and the dataset, link the
licence, and say that the images are cropped, resampled, overlaid or transformed. The dataset's page is
<https://www.10xgenomics.com/datasets/xenium-prime-ffpe-human-cervical-cancer>.

## 1. Download

Make a working folder and fetch three things from 10x Genomics. The sizes are those recorded in
`benchmarks/fetch/manifest.tsv` when these files were fetched for the benchmark.

| File | Size | Why |
| --- | --- | --- |
| `Xenium_Prime_Cervical_Cancer_FFPE_he_image.ome.tif` | 5,049,983,322 bytes (about 5.0 GB) | the H&E image, with its pixel size in the OME header |
| `Xenium_Prime_Cervical_Cancer_FFPE_he_imagealignment.csv` | 123 bytes | the alignment that Xenium Explorer saved for this section |
| `Xenium_Prime_Cervical_Cancer_FFPE_outs.zip` | not recorded here; see the dataset page | the Xenium output bundle. Three members are needed: `cells.parquet` (16,949,010 bytes), `nucleus_boundaries.parquet` (63,007,113 bytes) and `experiment.xenium` (2,903 bytes) |

```bash
mkdir cervix && cd cervix
BASE=https://cf.10xgenomics.com/samples/xenium/3.0.0/Xenium_Prime_Cervical_Cancer_FFPE
curl -L -C - -O $BASE/Xenium_Prime_Cervical_Cancer_FFPE_he_image.ome.tif
curl -L -C - -O $BASE/Xenium_Prime_Cervical_Cancer_FFPE_he_imagealignment.csv
curl -L -C - -O $BASE/Xenium_Prime_Cervical_Cancer_FFPE_outs.zip
unzip -j Xenium_Prime_Cervical_Cancer_FFPE_outs.zip cells.parquet nucleus_boundaries.parquet experiment.xenium -d xenium
```

The sizes of the stored copies were checked against this table (`ls -lL`: 5,049,983,322, 123, 16,949,010, 63,007,113 and 2,903 bytes). The
bundle also holds the morphology image, which the commands below do not read, so the zip can be deleted once the three
members are out. No published checksum for these files was found (`benchmarks/DATA_SOURCES.tsv`). TissueTie reads `cells.parquet` for the cell positions,
`nucleus_boundaries.parquet` for the nucleus-level test, and `experiment.xenium` for the Xenium pixel size (0.2125 um).

## 2. Check the alignment that shipped

The first question is whether the alignment you already have is good. With a Xenium folder, `check` finds the Explorer
alignment itself: the one `*imagealignment.csv` in the Xenium folder, else beside the image. Here it is beside the image, and
`check` prints one line saying so.

```bash
tissuetie check --molecular xenium --image Xenium_Prime_Cervical_Cancer_FFPE_he_image.ome.tif \
  --section cervix --report check_report.html
```

`check` measures that matrix on the windows and proposes nothing. It prints the tier or a refusal, the reasons and the `Next:` lines,
and exits with 0 when the placement is verified and 1 when it is not. `check_report.html` is the same result as one page that
opens from disk (see [`PROJECTS.md`](PROJECTS.md), "The quality report"). The file was written by Xenium Explorer, not fitted by
TissueTie, so it is measured as a supplied transform. `check` writes no project folder and no `measurement.json`; the report
holds the window map that says which windows were read.

Output on the cluster (exit code 0, wall time 1 min 40 s, peak memory 4.0 GB). The verdict line is on the standard output; the
progress lines, including the one that names the alignment file, are on the standard error:

```text
cervix/layer: nucleus_verified, 1.63 um on tissue the transform was not fitted to (428446 nucleus centroids); limits 3 um for cells and 28 um for tissue; transform: Explorer alignment Xenium_Prime_Cervical_Cancer_FFPE_he_imagealignment.csv
```

```text
cervix: checking the Explorer alignment <benchmark_archive>/sets/cervix_5k/Xenium_Prime_Cervical_Cancer_FFPE_he_imagealignment.csv, found beside the image
cervix: 839632 nucleus centroids from nucleus_boundaries.parquet verify the placement at nucleus level
report written to <work>/validation/ttdoc/cervix/check_report.html
```

The file was found beside the image, as described, and named. The paths are those of the stored copies because the files in the
working folder were links. `check_report.html` is 1.39 MB (1,390,506 bytes). In this run the Explorer alignment as shipped is
measured at 1.63 um on the 90th percentile of the windows it read: 3,856 windows measured, 22 inconclusive and 2 not measurable.

## 3. Align from scratch

`align` proposes placements, measures each on windows the fit did not use, and writes a project folder. It does not start from the
shipped alignment unless you pass it with `--alignment`.

```bash
tissuetie align xenium --image Xenium_Prime_Cervical_Cancer_FFPE_he_image.ome.tif \
  --out project --section cervix --report align_report.html
```

The progress lines go to the standard error and the verdict line to the standard output. Output on the cluster (exit code 0, wall
time 3 min 48 s, peak memory 4.1 GB):

```text
cervix/layer: nucleus_verified, 0.36 um on tissue the fit did not see, verified
```

```text
cervix: Xenium pixel size 0.2125 um read from xenium/experiment.xenium.
cervix: aligning 840387 cells (xenium) to Xenium_Prime_Cervical_Cancer_FFPE_he_image.ome.tif
cervix: 839632 nucleus centroids from nucleus_boundaries.parquet verify the placement at nucleus level
cervix: overlay picture of 20000 of 840387 points over the image written to project/sections/cervix/layer/overlay.jpg
written to <work>/validation/ttdoc/cervix/project
report written to <work>/validation/ttdoc/cervix/align_report.html
```

`project/` holds `project.json`, `project/summary.tsv` and, under `sections/cervix/layer/`, `transform.json` (4,491 bytes), `measurement.json`
(4.4 MB) and `overlay.jpg` (1.9 MB); `align_report.html` is 3.98 MB (3,981,822 bytes). The H&E file is over 2 GB, so the record keeps a
partial SHA-256 of it (the first and last 64 MB); add `--hash full` to `align` to hash the whole file. The run time and peak memory
of each section are also in `project/summary.tsv`, columns `wall_s` and `peak_rss_mb` (224.3 s and 4013.0 MB for this section; the
command's own wall time above includes reading the inputs).

To start from the shipped alignment instead and compare, give it as a candidate:

```bash
tissuetie align xenium --image Xenium_Prime_Cervical_Cancer_FFPE_he_image.ome.tif \
  --alignment Xenium_Prime_Cervical_Cancer_FFPE_he_imagealignment.csv --out project --section cervix_from_explorer
```

Output on the cluster (exit code 0, wall time 2 min 46 s, peak memory 4.1 GB):

```text
cervix_from_explorer/layer: nucleus_verified, 0.36 um on tissue the fit did not see, verified
```

```text
cervix_from_explorer: Xenium pixel size 0.2125 um read from xenium/experiment.xenium.
cervix_from_explorer: aligning 840387 cells (xenium) to Xenium_Prime_Cervical_Cancer_FFPE_he_image.ome.tif
cervix_from_explorer: 839632 nucleus centroids from nucleus_boundaries.parquet verify the placement at nucleus level
cervix_from_explorer: overlay picture of 20000 of 840387 points over the image written to project/sections/cervix_from_explorer/layer/overlay.jpg
cervix_from_explorer: Explorer alignment matrix: Xenium_Prime_Cervical_Cancer_FFPE_he_imagealignment.csv was read: it maps H&E pixels to Xenium pixels of 0.2125 um with a scale of 1.29, which implies 0.27412 um per H&E pixel, the pixel size of the H&E image; it is measured as a candidate like any other.
written to <work>/validation/ttdoc/cervix/project
```

Read the two numbers with care. `check` of the file as shipped gave 1.63 um (above); this `align` reports 0.36 um for a section
whose source is `supplied`. They are the same file but not the same matrix. A file given with `--alignment` is a starting
placement, not a final one: `align` measures it as the candidate it is, and here no search ran, because the file already earned the
nucleus tier on its own measurement (its record lists only that file as a candidate and has no search block). Every aligned section
then gets the last step, the polish (`docs/MEASUREMENT.md`, "The polish"): a correction fitted to the offsets of the fit windows,
kept only when its gain on the select windows has a lower bound above zero. The polish block in this section's evidence reads one
affine round from 1,932 fit windows, a gain lower bound of 1.16 um, a largest movement of the tissue of 2.28 um, and a 90th
percentile of the select offsets of 1.625 um before and 0.348 um after. So the stored `transform.json` is the shipped placement
after polishing, which is why a later `tissuetie check` of it gave 0.35 um on 428,659 nucleus centroids, while `check` of the CSV
given by name gave 1.63 um again (a second, short job, 2341301, with the same environment) and the stored record's own
cross-check against the file reads a 90th percentile of 1.59 um on 2,000 sampled cells. The section fitted from scratch ends at the
same placement (its polish ends at a rotation of 90.7697 degrees and a scale of 0.999005, as this one does).

In short: use `check` to grade an alignment exactly as it ships, which changes nothing (1.63 um here), and use `align --alignment`
to start from it and improve it (0.36 um here).

Both sections are then in `project/`. `tissuetie export project --kind report` writes one page for the two of them:

```bash
tissuetie export project --kind report
```

Output on the cluster (exit code 0, wall time 3 s, peak memory 216 MB):

```text
project/exports/report.html
```

`project/exports/report.html` is 7.96 MB (7,958,344 bytes). `tissuetie serve project` opens the review app to look at the overlay and what was tried; it was not run here.

## 4. Use the result: SpatialData

A section that has a tier can be exported. Here the recipe is [`recipes/spatialdata.md`](recipes/spatialdata.md), which needs the
optional extra (`pip install "tissuetie[spatialdata]"`). **Not run:** the cluster environment of this run does not have
`spatialdata` (`import spatialdata` fails), so neither this command nor the Python block below was run, and the size of the
exported object on disk was not measured.

```bash
tissuetie export project --kind spatialdata --section cervix --out export
```

```python
import spatialdata as sd
from spatialdata import transform

sdata = sd.read_zarr("export/cervix_layer.zarr")
placed = transform(sdata["points"], to_coordinate_system="tissue_um").compute()
```

`placed` holds the cell positions in micrometres in the H&E image's frame. The object includes a copy of the H&E at its own
pixel size with three downsampled levels, so it needs disk space of the order of the slide's size. A section that ended `pending` is refused, with the reason, by every export kind except `summary` and `report`. The other
programs have their own recipes in [`recipes/`](recipes/README.md).

## What this page does not show

It shows one section on one development dataset, run once, so it says nothing about how often a shipped Explorer alignment is
1.6 um off or how well `align` does on other tissue; the benchmark results are in the paper's package, not here. The 0.36 um is
the 90th percentile of the offsets in the 963 report windows of this section (the windows not used to fit or select), and a
placement within 3 um is called nucleus-level; it is not the distance to a true placement, which no one holds. The SpatialData
export and the review app were not run. The numbers above are from one run; the tool's seed is 0 and no repeat was made.
