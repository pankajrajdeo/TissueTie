# squidpy

Convention: aligned positions are in the H&E image's level 0, origin at its top left corner, x to the right, y down, and
an integer pixel coordinate is the pixel's top left corner (pixel i spans i to i + 1). A section without a tier is not
joined to its image: `tissuetie apply` refuses it, and `scanpy.md` leaves it out before this recipe starts.

## You need

- The object `adata` built by the code blocks of `scanpy.md` (positions in H&E pixels, `uns["spatial"]` with the
  thumbnail and scale factors, `obs["tier"]`).
- `pip install squidpy` (tested versions: `docs/INSTALL.md`).

## Code

```python
import pandas as pd
import squidpy as sq

library_id = "S1"
adata.obs["library_id"] = pd.Categorical([library_id] * adata.n_obs)
sq.pl.spatial_scatter(adata, library_id=library_id, img_res_key="hires", color="tier", save="squidpy_tiered.png")
```

Image features per spot, from the thumbnail, over a disc of `spot_diameter_fullres`:

```python
spatial = adata.uns["spatial"][library_id]
img = sq.im.ImageContainer(spatial["images"]["hires"], library_id=library_id,
                           scale=spatial["scalefactors"]["tissue_hires_scalef"])
sq.im.calculate_image_features(adata, img, library_id=library_id, features="summary", key_added="img_features",
                               spot_scale=1.0, n_jobs=1, show_progress_bar=False)
```

## You get

- A scatter of the spots on the H&E coloured by tier.
- `adata.obsm["img_features"]`: one row per spot, with the mean, standard deviation and quantiles of each colour channel
  inside the spot's disc. The feature rows are in the order of `adata.obs_names`, so they join to the molecules.

## What it does not do

- The features are cut from the thumbnail (long side at most 2000 px), not from level 0. On a large slide a 55 micrometre
  disc is then only a few pixels across. Build the `ImageContainer` from a finer level of the slide when you need more.
- No per-spot tier: every spot carries its section's tier. `adata.obs["window_state"]` says which spots sit in unread windows.
- Only `features="summary"` is shown. The other feature sets (`texture`, `histogram`, `segmentation`) read the same
  container the same way and were not run here.
