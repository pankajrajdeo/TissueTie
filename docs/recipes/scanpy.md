# scanpy and AnnData

Convention: aligned positions are in the H&E image's level 0, origin at its top left corner, x to the right, y down, and
an integer pixel coordinate is the pixel's top left corner (pixel i spans i to i + 1). A section without a tier is not
joined to its image: `tissuetie apply` refuses it, and this recipe leaves it out.

## You need

- A project folder from `tissuetie align` (here `project/`, section `S1`, layer `layer`) and the molecular files it was made
  from, still where `project.json` says.
- Your AnnData, whose `obs_names` are the ids of the points in the file you aligned (the barcodes of a Visium folder, the
  `cell_id` or `id` column of a cell table, else the row numbers `0, 1, 2 ...`).
- `pip install 'tissuetie[anndata]' scanpy` (tested versions: `docs/INSTALL.md`).

## Code

The first block stands in for your own object: replace it with `sc.read_h5ad(...)`.

```python
import subprocess

import anndata as ad
import numpy as np
import pandas as pd
import scanpy as sc


def stand_in(table):
    ids = pd.read_csv(table)["id"].astype(str)
    counts = np.random.default_rng(0).poisson(2.0, (len(ids), 5)).astype(np.float32)
    return ad.AnnData(counts, obs=pd.DataFrame(index=ids))
```

`export --kind anndata` writes what scanpy and squidpy read for one section: the points in H&E pixels, the thumbnail, the
scale factors, the tier, error and version. The recipe puts that on your object.

```python
def align(adata, section):
    run = subprocess.run(["tissuetie", "export", "project", "--kind", "anndata", "--section", section, "--out", "export"],
                         capture_output=True, text=True)
    if run.returncode:
        print(run.stderr.strip())
        return None
    geo = ad.read_h5ad(f"export/{section}_layer.h5ad")
    out = adata[geo.obs_names].copy()
    out.obsm.update({k: geo.obsm[k] for k in ("spatial", "spatial_um", "spatial_layer")})
    out.uns["spatial"] = geo.uns["spatial"]
    out.obs["section"] = section
    out.obs["window_state"] = geo.obs["window_state"]
    for key, column in (("tier", "tier"), ("residual_um", "residual_um"), ("tissuetie_version", "tissuetie_version")):
        out.obs[column] = geo.uns["tissuetie"][key]
    return out
```

A section without a tier is refused by name and comes back as `None`; it is dropped before the sections are joined.

```python
sections = {"S1": stand_in("spots.csv"), "S2": stand_in("spots.csv")}
aligned = {name: align(a, name) for name, a in sections.items()}
aligned = {name: a for name, a in aligned.items() if a is not None}
adata = ad.concat(aligned, uns_merge="unique")
adata = adata[adata.obs["tier"].isin(["nucleus_verified", "tissue_verified"])].copy()
sc.pl.spatial(adata, img_key="hires", library_id="S1", color="tier", show=False, save="_tiered.png")
```

## You get

- `adata.obsm["spatial"]`: positions in level 0 pixels of the H&E, pixel-edge convention (`docs/FORMATS.md`);
  `adata.obsm["spatial_um"]`: the same in micrometres of the H&E frame; `adata.obsm["spatial_layer"]`: the positions in the
  layer's own frame, in micrometres.
- `adata.obs["tier"]`, `["residual_um"]` and `["tissuetie_version"]`: the section's measured tier, its error in
  micrometres on tissue the fit did not see, and the version that measured it. The tier is the section's: every spot of
  a section carries the same value.
- `adata.obs["window_state"]`: the state of the 160 micrometre window each point falls in (`measured`, `inconclusive`,
  `not_measurable`, `outside`, `not_listed`), so unread areas can be filtered per point.
- `adata.uns["spatial"]["S1"]`: a thumbnail of the slide (long side at most 2000 px) and the scale factors
  `sc.pl.spatial` and `sq.pl.spatial_scatter` read. `spot_diameter_fullres` is 55 micrometres over the H&E pixel size for
  Visium, else the median distance between neighbouring points; set it yourself for a different spot size.
- `S2`, whose tier is pending, is absent from `adata`. To keep sections with the tier `region_level` (the right piece of
  tissue, not the right spot) add it to the list in the filter.

## What it does not do

- A tier belongs to a section, not to a spot. Points in unread windows of a tiered section stay in the object; filter on
  `window_state`.
- A section whose transform is a warp is exported too, with the warp applied to the points.
- scanpy draws the thumbnail with pixel centres at integer coordinates and multiplies positions by the scale factor,
  so a point is drawn half a thumbnail pixel from where the pixel-edge convention puts it.
