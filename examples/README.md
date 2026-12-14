# Examples

## quickstart.sh

A run that needs no download and no data of your own. It writes a synthetic sample with `tissuetie demo`, runs the two
`align` commands that `demo` prints (one on a cell table, one on a Space Ranger folder), writes the summary table with
`tissuetie export --kind summary` and prints where the outputs are.

```
pip install -e .
sh examples/quickstart.sh            # works in a new temporary folder
sh examples/quickstart.sh MY_FOLDER  # or in a folder you name
```

The sample is made-up tissue. It shows the commands and the files they write; its numbers say nothing about how the tool
performs on real slides. On the machine this page was checked on (macOS, one run) the script took 21 seconds, and the summary table's `peak_rss_mb` column
reads 565 and 731 MB for the two sections. The run needs `tissuetie` on the PATH, which `pip install` provides.

## Output of a run

The absolute path that `align` prints is shortened to `<work>`, the working folder. The output is the real output of one run, with the usage lines of `demo` cut to `...`.

```
Wrote a synthetic sample (6.4 MB) in demo_sample: slide.ome.tiff, a synthetic H&E slide with its pixel size; cells/, 8961 cells with their nucleus positions; visium/, 175 spots in a Space Ranger folder.
It is made-up tissue, so use it to learn the commands, not to judge the tool. Next, run these:
  ...
cells: aligning 8961 cells (xenium) to slide.ome.tiff
cells: 8961 nucleus centroids from nucleus_boundaries.csv verify the placement at nucleus level
cells: overlay picture of 8961 of 8961 points over the image written to demo_sample/project/sections/cells/layer/overlay.jpg
written to <work>/demo_sample/project
cells/layer: nucleus_verified, 0.0 um on tissue the fit did not see, verified
spots: Space Ranger positions tissue_positions.csv read as a CSV with a header row (Space Ranger 2.0 and later).
spots: aligning 175 spots (visium) to slide.ome.tiff
spots: overlay picture of 175 of 175 points over the image written to demo_sample/project/sections/spots/layer/overlay.jpg
written to <work>/demo_sample/project
spots/layer: tissue_verified, 0.34 um on tissue the fit did not see, verified
demo_sample/project/exports/summary.tsv

Outputs are in <work>/demo_sample
  sample data:   <work>/demo_sample/slide.ome.tiff, cells/, visium/
  project:       <work>/demo_sample/project/project.json
  per section:   <work>/demo_sample/project/sections/<section>/layer/{transform.json,measurement.json,overlay.jpg}
  summary table: <work>/demo_sample/project/exports/summary.tsv
```

The cell section earns `nucleus_verified` (limit 3 um) and the spot section `tissue_verified` (limit 28 um). The spot
layer's tier is an image-to-image result, as [`docs/MEASUREMENT.md`](../docs/MEASUREMENT.md) explains. The summary table
has one row per section with the tier, the residual, the proposer that supplied the kept placement and the reasons for
any refusal; [`docs/TUTORIAL.md`](../docs/TUTORIAL.md) explains each line of this output and shows how to open the
project in the review app.

## What to do next

- Use the output in another program: [`docs/recipes/`](../docs/recipes/README.md).
- Run on your own data: `tissuetie align DATA --image SLIDE.ome.tif --out PROJECT`; the accepted files are in
  [`docs/FORMATS.md`](../docs/FORMATS.md).
