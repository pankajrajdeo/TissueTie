# What the tiers permit, and why alignment error matters

## What it is for

A model that predicts gene expression or cell types from an H&E image learns from pairs: this piece of image, these
molecules. If the image and the molecular positions are in different frames, the pairs mismatch. Gross errors (a
mirrored image, a frame hundreds of micrometres off, a different scan) clearly matter. How much a small offset matters
is less clear: in the one paper found that tested it, a 22 micrometre shift made no measurable difference to matched
expression at 100 micrometre spot pitch (arXiv 2511.14613, section-to-section, one dataset). Single-cell platforms are where small shifts are expected to count, and this has not been tested here.
Public paired datasets rarely state how well they are aligned. TissueTie produces the alignment, measures it on windows
not used to choose the fit, and gives each section a tier that says what the pair can be used for.

## What the tiers permit

A tier is earned from a measured error on windows not used to choose the fit; it is not assigned by a person or a script. The
limits are the defaults of `limits.*` in `tissuetie.toml`. What each permits depends on the size of the molecular unit:

| Tier | Error limit | Xenium cells (taken as 10 um across) | Visium spots (55 um across, 100 um pitch) | Visium HD bins (2, 8 or 16 um) |
| --- | --- | --- | --- | --- |
| `nucleus_verified` | 3 um | a third of a cell: a cell can be paired to its own nucleus | 5 percent of a spot | 1.5 bins at 2 um, a third of a bin at 8 um: bins can be paired to nuclei from 8 um up |
| `tissue_verified` | 28 um | nearly three cells: the right structure, not the right cell, so use neighbourhoods | 0.28 of the pitch: spot-level pairing | 14 bins at 2 um, 3.5 at 8 um, 1.75 at 16 um: pool bins to 28 um or more before pairing |
| `region_level` | 100 um, a stored tier | ten cells: the right piece of tissue only | one pitch: a region summary, not a spot | a region summary |
| `pending` | not measured, above 28 um, or too little of the section read | do not pair | do not pair | do not pair |

This table is the arithmetic of each limit against each unit. It is not a measurement of how much each limit
changes a downstream model. The measurement awards `nucleus_verified` and `tissue_verified` only; `region_level` is a tier a
record stores for a layer whose unit is `regions`, and a pending record is never read as region level from its residual.
A placement that conflicts with the image (the layer's footprint does not fit the tissue, or the scale it implies is more
than 5 percent from the declared pixel size) is `pending` however small its error, with the reason code
`footprint_conflict` or `scale_conflict`.

What a tier measured depends on the layer. For a Xenium or other cell layer it is the offset of the layer's own nuclei
from the H&E nuclei. For a spot, bin or serial-section layer a tier is an image-to-image result: it verifies the
registration of the H&E image to the layer's own image, not where the layer's points sit in that image, so a layer whose
points were displaced inside a correct image frame keeps its tier. The footprint, covered-share and on-tissue checks that
could notice that are written to the record as cautions with their values and send the section to review; a layer with
no image of its own gets no tier by this route.

## The three names of each tier

The files, the review app and the paper name the same tier differently:

| In the files | In the review app and the diagram | In the paper |
| --- | --- | --- |
| `nucleus_verified` | Cell-accurate | Nucleus-verified |
| `tissue_verified` | Tissue-accurate | Tissue-verified |
| `pending` | Not usable yet | Pending |
