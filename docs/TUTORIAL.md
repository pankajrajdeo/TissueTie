# Tutorial: align the sample

This page uses only the sample that `tissuetie demo` writes, so you need no data of your own. It takes a few minutes. The
sample is made-up tissue: it teaches the commands and what the output means, and it says nothing about how well the tool
works on real slides. Every shell block below is run by `tests/test_tutorial.py`, except the install line.

## 1. Install

From a checkout of this repository:

```bash untested
pip install -e ".[app]"
```

The `app` extra is needed only for step 8. The review app it serves is built once, with `python tools/package_web.py --build`
(Node 18 or newer and pnpm); steps 2 to 7 work without it.

## 2. Write the sample

```bash
tissuetie demo MY_DEMO
```

`demo` writes about 6 MB into a new or empty folder and prints the commands to run next:

```text
Wrote a synthetic sample (... MB) in MY_DEMO: slide.ome.tiff, ...
  tissuetie align MY_DEMO/cells --image MY_DEMO/slide.ome.tiff --out MY_DEMO/project --section cells
  tissuetie align MY_DEMO/visium --image MY_DEMO/slide.ome.tiff --out MY_DEMO/project --section spots
  tissuetie serve MY_DEMO/project
```

The folder holds `slide.ome.tiff` (a synthetic H&E slide with its pixel size), `cells/` (a cell table, with the position of
every nucleus in `nucleus_boundaries.csv`, as a Xenium folder has) and `visium/` (spot positions, scale factors and
`tissue_hires_image.png`, as a Space Ranger folder has). `demo` refuses a folder that already holds files.

## 3. Align the cells

```bash
tissuetie align MY_DEMO/cells --image MY_DEMO/slide.ome.tiff --out MY_DEMO/project --section cells
```

The progress lines and the path of the project folder go to the error stream. The verdict is one line on the output:

```text
cells/layer: nucleus_verified, ... um on tissue the fit did not see, verified
```

Read it from left to right. `cells/layer` is the section and the layer. `nucleus_verified` is the tier: the cells'
nuclei lie within 3 um of the nuclei in the image, measured on windows of tissue that the fit did not use. The number is
that measured error. `verified` is the status: nothing is left for a person to review. The other tiers are `tissue_verified`
(within 28 um) and `pending` (not measured, or worse: a section never gets a tier from an error above 28 um). A fourth tier,
`region_level`, is stored only for a layer that is regions to begin with. The table in the README says what each one permits. The error here is tiny because the sample's nuclei are exact; a real slide will not give a number this
small.

## 4. Align the spots

```bash
tissuetie align MY_DEMO/visium --image MY_DEMO/slide.ome.tiff --out MY_DEMO/project --section spots
```

```text
spots/layer: tissue_verified, ... um on tissue the fit did not see, verified
```

The route for spot layers gives `tissue_verified` at best. Its tier comes from matching
`tissue_hires_image.png`, the spots' own image, to the slide, so it says that the two images are registered; the README
explains what that does and does not show. Both sections are now in `MY_DEMO/project`.

## 5. Read a Next line

Give the cell table without the file that holds the nuclei:

```bash
cp MY_DEMO/cells/cells.csv MY_DEMO/cells_only.csv
tissuetie align MY_DEMO/cells_only.csv --image MY_DEMO/slide.ome.tiff --out MY_DEMO/project --section cells_only
```

```text
cells_only/layer: tissue_verified, ... um on tissue the fit did not see, verified
Next: Only cell centres were given, so the nucleus-level test did not run ...
```

Under the verdict, `align` and `check` print one `Next:` line for each thing you can do about a result that is not verified,
or that could reach a higher tier. Here the cell centres alone can reach `tissue_verified`; the line names the file
(`nucleus_boundaries.parquet` or `.csv`, beside the cell table) that lets the nucleus-level test run, which is what `cells/`
holds. When a layer has no image of its own, or too little tissue could be read, the line says so and what to give. The
same lines go into the `next_steps` column of the summary in step 8.

## 6. Check a transform

```bash
tissuetie check MY_DEMO/project/sections/cells/layer/transform.json --molecular MY_DEMO/cells --image MY_DEMO/slide.ome.tiff --section cells
```

```text
cells/layer: nucleus_verified, ... um on tissue the transform was not fitted to ...
```

`check` measures a transform that already exists, without proposing anything. It exits with 0 when the result is verified
and 1 when it is not, so a script can test it.

The transform may also be an alignment from another tool: a Xenium Explorer alignment CSV, or six numbers `a,b,tx,c,d,ty`
that take layer micrometres to tissue micrometres. This is how a lab that has already aligned its data grades that
alignment, and it needs no `align` first. The cells of the sample sit 900 um and 600 um away from where its slide has them,
so these six numbers undo that:

```bash
tissuetie check 1,0,-900,0,1,-600 --molecular MY_DEMO/cells --image MY_DEMO/slide.ome.tiff
```

```text
slide: ... nucleus centroids from nucleus_boundaries.csv verify the placement at nucleus level
slide/layer: nucleus_verified, ... um on tissue the transform was not fitted to ... six numbers given, ...
```

Six numbers that are wrong are measured the same way and end `pending`, with a `Next:` line, and the exit code is 1.

## 7. Move a table of coordinates

```bash
tissuetie apply MY_DEMO/project MY_DEMO/cells/cells.csv --section cells --out MY_DEMO/cells_in_image.csv
head -n 1 MY_DEMO/cells_in_image.csv
```

```text
cell_id,x_centroid,y_centroid,tissue_x_um,tissue_y_um,tissue_x_px,tissue_y_px,window_state
```

`apply` adds the position of every cell in the slide's frame, in micrometres and in pixels, and says for each whether its
window was measured. A section with no tier is refused.

## 8. Export the summary and look at it

```bash
tissuetie export MY_DEMO/project --kind summary
```

The table `MY_DEMO/project/exports/summary.tsv` has one row per section and layer: its tier, error, status, reasons and
`next_steps`. Then open the review app:

```bash
tissuetie serve MY_DEMO/project --no-browser
```

```text
tissuetie serve: http://127.0.0.1:.../t/.../
```

Open the printed address once in your browser. It sets the access token, and the server listens on this machine only.
Leave `--no-browser` out and the browser opens by itself. Stop the server with Ctrl-C. If `serve` says the review app is
not built, see step 1. The app does not show the `Next:` lines yet.

## Your own data

The command is the same with your files: `tissuetie align YOUR_MOLECULAR_DATA --image YOUR_SLIDE --out PROJECT`. The README
lists the accepted inputs, `docs/FORMATS.md` their names and units, and `docs/recipes/` how to use the result in other
programs.
