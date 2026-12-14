# Licences of what TissueTie depends on and ships

TissueTie is released under the BSD 3-Clause licence (`LICENSE`). Every package TissueTie imports is under a permissive
licence (MIT, BSD, Apache-2.0 or equivalent), so the package can be used in academic, core-facility and commercial settings.
Three packages that the optional extras pull in are under the Mozilla Public License 2.0, a file-level copyleft; see
"Pulled in by the dependencies". The licence names below were read from each package's own metadata on 11 December 2026, at
the versions shown; a later version can change its licence, so check again before a release. The list of what
`src/tissuetie` imports was taken from its source on 12 December 2026 (`ast` scan of every `import` and `from ... import`).

## Python packages the installed tool imports

| Package | Version read | Licence | Needed for |
| --- | --- | --- | --- |
| numpy | 1.26.4 | BSD-3-Clause | everything |
| scipy | 1.17.1 | BSD-3-Clause | everything |
| pandas | 2.3.3 | BSD-3-Clause | tables |
| pillow | 12.3.0 | MIT-CMU | images |
| tifffile | 2026.3.3 | BSD-3-Clause | TIFF and OME-TIFF |
| zarr | 3.1.5 | MIT | pyramids |
| imagecodecs | 2026.1.14 | BSD-3-Clause | image compression |
| pydantic | 2.10.6 | MIT | records |
| pyyaml | 6.0.4 | MIT | settings |
| opencv-python-headless | 4.11.0.86 | Apache-2.0 | image features |
| pyarrow | 21.0.0 | Apache-2.0 | parquet tables |
| threadpoolctl | 3.8.0 | BSD-3-Clause | thread limits |
| h5py (extra `h5ad`) | 3.16.0 | BSD-3-Clause | AnnData `.h5ad` files |
| anndata (extra `anndata`) | 0.12.19 | BSD-3-Clause | `export --kind anndata` |
| spatialdata (extra `spatialdata`) | 0.7.3 | BSD-3-Clause | `export --kind spatialdata` |
| itk-elastix (extra `elastic`) | 0.21.0 | Apache-2.0 | elastic refinement |
| fastapi (extra `app`) | 0.165.0 | MIT | review app server |
| uvicorn (extra `app`) | 0.55.0 | BSD-3-Clause | review app server |
| starlette (installed with fastapi; imported by the review app server) | 1.10.0 | BSD-3-Clause | review app server |
| pytest, httpx (extra `test`) | 9.2.0, 0.29.0 | MIT, BSD-3-Clause | tests only |

Two binary wheels carry compiled third-party libraries under their own terms:

- `opencv-python-headless`: its `LICENSE-3RD-PARTY.txt` includes libraries under the LGPL (FFmpeg among them). They are
  dynamically linked inside the wheel and TissueTie does not use video functions. A company that redistributes the
  wheel should read that file.
- `h5py`: its wheels bundle the HDF5 library and the LZF filter; their licence texts (`licenses/hdf5.txt`, `lzf/LICENSE.txt`,
  and those of PyTables, Python and stdint) ship in the wheel's `dist-info/licenses` folder.
- `imagecodecs`: its wheels bundle codec libraries, each under its own licence, listed in that project's README.

## Pulled in by the dependencies

Read from the licence metadata of a new environment with every extra and `test` installed (Python 3.11, 12 December 2026).
None is imported by `src/tissuetie` directly, none is modified or bundled by TissueTie.

| Package (pulled in by) | Licence |
| --- | --- |
| numcodecs, donfig, google-crc32c, packaging (zarr) | MIT, MIT, Apache-2.0, Apache-2.0 or BSD-2-Clause |
| python-dateutil, pytz, tzdata (pandas) | BSD-3-Clause (Apache-2.0 dual), MIT, Apache-2.0 |
| pydantic-core, annotated-types, typing-inspection (pydantic) | MIT |
| typing-extensions (pydantic, fastapi) | PSF-2.0 |
| click, h11, anyio, idna, annotated-doc, opentelemetry-api (uvicorn, fastapi, starlette, httpx) | BSD-3-Clause, MIT, MIT, BSD-3-Clause, MIT, Apache-2.0 |
| itk, itk-core, itk-numerics, itk-filtering, itk-io, itk-registration, itk-segmentation (itk-elastix) | Apache-2.0 |
| natsort, array-api-compat, scverse-misc (anndata) | MIT, MIT, BSD-3-Clause |
| **legacy-api-wrap, session-info2 (anndata)** | **MPL-2.0** |
| dask, ome-zarr, xarray, geopandas, shapely (spatialdata) | BSD-3-Clause, BSD-2-Clause, Apache-2.0, BSD-3-Clause, BSD-3-Clause |
| **tqdm (spatialdata)** | **MPL-2.0 AND MIT** |
| **certifi (httpx, extra `test` only)** | **MPL-2.0** |
| httpcore, pytest, pluggy, iniconfig, Pygments (httpx, extra `test`) | BSD-3-Clause, MIT, MIT, MIT, BSD-2-Clause |

The `spatialdata` extra was added on 14 December 2026: spatialdata 0.7.3 was installed with Python 3.11.13 on macOS and every one of its
112 installed distributions was scanned for GPL, LGPL and MPL in its licence metadata; the only hits are certifi, legacy-api-wrap,
session-info2 and tqdm, and the packages named above were read individually.

The MPL-2.0 packages (legacy-api-wrap and session-info2 through the `anndata` and `spatialdata` extras, tqdm through the `spatialdata`
extra, certifi through the `test` extra) are
accepted: the licence is file-level, the packages are installed unmodified as separate distributions, used through their
public interfaces and not bundled in the wheel, and the licence asks that changes to their own files be shared, which does
not arise. They are the reason the sentence "every dependency is permissive" is not made without the exception: a user who
cannot accept MPL-2.0 in an environment installs without the `anndata` and `spatialdata` extras (and without `test`). The `anndata` extra also
keeps pandas below 3 (documented in the README).

## JavaScript bundled in the wheel (the review app)

| Package | Version | Licence |
| --- | --- | --- |
| react, react-dom | 18.3.1 | MIT |
| clsx | 2.1.1 | MIT |
| tailwind-merge | 2.6.2 | MIT |
| lucide-react | 0.555.0 | ISC |
| jspdf | 2.5.2 | MIT |
| svg2pdf.js | 2.7.0 | MIT |
| html2canvas (pulled in by jspdf) | 1.4.1 | MIT |
| canvg (pulled in by jspdf) | 3.0.11 | MIT |
| fflate (pulled in by jspdf) | 0.8.4 | MIT |
| dompurify (pulled in by jspdf) | 2.5.9 | MPL-2.0 or Apache-2.0; used under Apache-2.0 |

## What is not a dependency

Tools under non-commercial, research-only, share-alike or copyleft terms are never imported or shipped. Some are run
separately for the benchmark, as comparison only, where their licence allows research evaluation; `docs/MODELS.md` and
`docs/LANDSCAPE.md` list them with their terms. Vendor file formats are read; vendor code is not used.

## Ideas taken from other tools

No code from another alignment tool is in the package. histoalign (MIT) was read for the preparation of a fluorescence
reference (the nuclear channel on a log scale), the reduction of the orientation search to the mirror and the use of the
nucleus polygon centroids; each was written afresh in `propose/reference_reader.py`, `propose/image_features.py` and
`propose/nucleus_layer.py` and is credited in `docs/MEASUREMENT.md`. PHARAOH (research-use licence) was read for its
published method only.

## Build-time only: the figures (`docs/figures/`)

Used to draw the logo and the README picture; none of it is in the wheel or imported by the package.

| Package | Version | Licence | Use |
| --- | --- | --- | --- |
| @fontsource/inter (Inter, The Inter Project Authors) | 5.3.1 | SIL Open Font License 1.1 | the typeface of the figures; its glyph shapes are embedded as outlines in the logo SVGs, which the licence allows; the font files are read from `web/node_modules` at build time and are not committed |
| opentype.js | 2.0.1 | MIT | reading Inter's glyph outlines to turn the logo's text into paths |
| playwright-core | 1.66.0 | Apache-2.0 | drives the locally installed Chrome to render the page; downloads nothing |

## Third-party datasets and licences

The benchmark in `benchmarks/` uses public datasets from 10x Genomics (21 Xenium and 8 Visium HD sections).
No dataset is part of the software or of the wheel.

- Licence. Where the dataset's own page states it, the dataset is licensed under the Creative Commons Attribution 4.0
  International licence (CC BY 4.0, https://creativecommons.org/licenses/by/4.0/). The sentence on the saved pages reads:
  "This dataset is licensed under the Creative Commons Attribution 4.0 International (CC BY 4.0) license. 10x citation
  guidelines available here." CC BY 4.0 asks for attribution to the data's source; cite the dataset and follow 10x's citation
  guidelines.
- Record. `benchmarks/DATA_SOURCES.tsv` holds one row per benchmark dataset: the download prefix our own copy was fetched from,
  the dataset page, the licence sentence on that page, how the licence was verified, whether the page was matched to our exact
  sample, and whether pictures and derived files from it may be published. The licence evidence is kept apart from the sample
  match. Both were read by the owner from dataset pages saved from a browser and, for 12 more, in a browser on 2026-12-12, and are
  recorded as the owner's audit (`benchmarks/provenance/OWNER_BROWSER_AUDIT.tsv`). Where the owner recorded a published MD5, the
  MD5 of our retained original file was computed and compared.
- What is published. Pictures and derived files are published only for a dataset whose page shows our exact sample identifier
  (27 of 29 on 2026-12-12; one is a strong match, breast replicate 2, and one is unresolved, the 1.6.0 pancreas section, which is not
  the licensed 2.0.0 release). For those 2 only numbers are published, and files derived from them stay out of the release tree.
- Pictures. Images shown from these datasets are cropped, resampled, overlaid and spatially transformed, and each figure says
  so.
- Colorectal sections. Xenium P1, P2 and P5 and Visium HD colon cancer P1 and P5 and normal colon P3 and P5 come from
  Oliveira MF et al., "High-definition spatial transcriptomic profiling of immune cell populations in colorectal cancer",
  Nature Genetics 57(6):1512-1523 (2025), doi:10.1038/s41588-025-02193-3, PMID 40473992. The data are at GEO GSE280318
  (SuperSeries; Xenium GSE280314, GSM8594564 to GSM8594566; Visium HD GSE280315, GSM8594567 to GSM8594571). GEO states no
  licence, which is neither a grant nor a prohibition. The article is licensed CC BY-NC-ND 4.0 (Europe PMC, PMC12165841), which
  covers the article and not deposited files. The GitHub repository 10XGenomics/HumanColonCancer_VisiumHD has a modified MIT
  licence for software, which does not license data. The data licence is the CC BY 4.0 sentence on the 10x release page
  https://www.10xgenomics.com/platforms/visium/product-family/dataset-human-crc and on each sample tab, read by the owner in a
  browser on 2026-12-12. The sections are 5 um FFPE, adjacent or near-adjacent within 5 to 10 um across platforms. The audit is
  `benchmarks/PROVENANCE_AUDIT.md`.
- Zenodo records used by the benchmark carry their own licence in the record metadata, read on 2026-12-11 and listed in
  `benchmarks/fetch/archive_docs/LICENCES.md`.
- TissueTie's own BSD 3-Clause licence (`LICENSE`) covers the software and does not replace the licences of third-party data.

## In-house lung data

Institutional permission to publish or redistribute in-house lung images and donor-level metadata is not established in this
repository. Only aggregate numbers derived from such data are used here, and no permission is asserted by this file.
