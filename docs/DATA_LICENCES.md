# Third-party datasets and licences

The benchmark uses public datasets from 10x Genomics. Where a dataset's own page states it, the dataset is licensed under
CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). The source, the licence statement and how each was verified are
in `benchmarks/DATA_SOURCES.tsv`, one row per dataset. Images shown from these datasets are cropped, resampled, overlaid
and spatially transformed, and each figure says so. For a dataset whose page has not been confirmed for our exact sample,
only numbers are published (27 of 29 confirmed, 1 strong match and 1 unresolved on 2026-12-12; the audit is
`benchmarks/PROVENANCE_AUDIT.md`). The seven colorectal sections (Xenium P1, P2, P5; Visium HD colon cancer P1 and P5, normal
colon P3 and P5) are from Oliveira et al., Nature Genetics 57(6):1512-1523 (2025), doi:10.1038/s41588-025-02193-3, deposited
at GEO as GSE280318 (Xenium GSE280314, Visium HD GSE280315); the sections are 5 um FFPE, adjacent or near-adjacent within
5 to 10 um across platforms, and patients P1, P2, P3 and P5 link them. Their 10x sample tabs state CC BY 4.0 and the MD5 of our
retained H&E and alignment files equals the published values; the article's CC BY-NC-ND 4.0 covers the article, not the
data. Breast replicate 2 and the 1.6.0 pancreas section stay numbers only. TissueTie's own
BSD 3-Clause licence covers the software and does not replace the licences of third-party data.
