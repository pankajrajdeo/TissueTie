# Licences of the fetched data

Checked on 10 December 2026 (laptop clock 2026-12-11T01:14Z to 01:20Z).

## 10x Genomics files (cf.10xgenomics.com, 147 rows, 167.5 GB)

Verified from the dataset pages for part of the set. On 2026-12-12 the owner saved the individual 10x dataset pages from
a browser and had them audited (the owner's audit of saved dataset pages, 2026-12-12). All 26 saved pages state: "This
dataset is licensed under the Creative Commons Attribution 4.0 International (CC BY 4.0) license. 10x citation guidelines
available here." No conflicting licence was found. Of the 29 benchmark datasets, the page shows our exact sample
identifier for 27 (16 on the saved pages; 11 more on the owner's browser audit with equal MD5s of our retained files), is a strong match for 1 (breast replicate 2) and is unresolved for 1 (the 1.6.0 pancreas section). The
per-dataset result is `benchmarks/DATA_SOURCES.tsv`; the licence evidence and the sample match are separate columns there.
Pictures and derived files are published only for the 27 with the exact identifier; for the other 2 only numbers are.

Colorectal sections (read 2026-12-12): GEO GSE280318 (SuperSeries), GSE280314 (Xenium P1, P2, P5; GSM8594564 to GSM8594566)
and GSE280315 (Visium HD; GSM8594567 to GSM8594571) name our identifiers in sample titles and file names and state no licence.
The paper (Oliveira et al., Nature Genetics 57:1512-1523, 2025, doi:10.1038/s41588-025-02193-3) is CC BY-NC-ND 4.0, which
covers the article only. The owner read the 10x release page and each sample tab in a browser on 2026-12-12: CC BY 4.0, and the MD5 of our retained H&E and alignment files equals the published values; see
`benchmarks/PROVENANCE_AUDIT.md`.

Before that, the 10x dataset pages and the 10x terms page (www.10xgenomics.com) answered every automated read with HTTP 429
and a bot-check page ("Vercel Security Checkpoint", "Enable JavaScript to continue"), on 2026-12-11T01:14Z, from `curl`
with a generic client name and from the fetch tool. No bypass was attempted. The licence at fetch time therefore rested on
secondary sources:

- The SpatialData datasets page, https://spatialdata.scverse.org/en/latest/tutorials/notebooks/datasets/README.html,
  read 2026-12-11: "The data retains the license of the original published data." and "If you use the datasets please
  cite the original sources and double-check their license." Its licence table lists CC BY 4.0 for the Visium HD,
  Visium and Xenium rows.
- A web search on 2026-12-11 returned 10x dataset pages whose snippets state CC BY 4.0 (for example Visium HD human
  breast cancer fresh frozen, Visium HD 3' human mouse xenograft, Xenium human lung cancer post-Xenium technical note,
  and 10x's "Example Xenium Datasets" page). These are search results, not a page read.

No source found states terms that forbid research use or evaluation. Redistribution of the files themselves is not done:
they are kept on the archive for evaluation only. A figure made from a dataset is published only where
`benchmarks/DATA_SOURCES.tsv` says yes for it; for the 2 datasets marked no, the licence of our exact sample is still
to be confirmed on its page.

## Zenodo records (49 rows, 26.97 GB)

Read from the Zenodo record metadata (https://zenodo.org/api/records/<id>, field `metadata.license`) on
2026-12-11T01:19Z:

| Record | Licence |
| --- | --- |
| 20199229 | cc-by-4.0 |
| 21713660 | cc-by-4.0 |
| 17508360 | cc-by-4.0 |
| 15548055 | cc-by-4.0 |
| 15550908 | cc-by-4.0 |

CC BY 4.0 requires attribution to the authors of each record; cite the record and its paper.
