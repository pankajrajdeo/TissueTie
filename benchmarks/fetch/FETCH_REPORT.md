# Fetch report: TissueTie benchmark data

Fetched on 10 December 2026 (UTC 11 December, 01:20 to 03:55) onto the lab's cluster archive. Everything in this report was
read from the job logs and from `MANIFEST_FETCHED.tsv` (copy beside this file; the original is on the archive).

## Result

All 196 rows of `benchmarks/fetch/manifest.tsv` are on the archive: 196 files, 194,517,360,366 bytes (194.52 GB, equal to the sum of the
manifest's `bytes_on_disk`), no `.partial` file left, every row `ok`.

| Priority | Rows | Bytes on disk (GB) | Manifest (GB) |
| --- | --- | --- | --- |
| 1 | 116 | 131.189 | 131.189 |
| 2 | 27 | 23.209 | 23.209 |
| 3 | 53 | 40.119 | 40.119 |
| all | 196 | 194.517 | 194.517 |

By host: 10x file server `cf.10xgenomics.com` 147 rows, 167.546 GB; Zenodo 49 rows, 26.972 GB. Bytes read from the servers, summed over
every attempt (including the 256 KB tail read per zip member): 194,530,248,671, against the manifest's `bytes_transferred` total of 194,499,312,139 plus the
tail reads. No whole `outs.zip` bundle was downloaded.

Destination: `<benchmark_archive>/` (a sibling of `LungChat_HE_pretraining`, not inside it),
with `sets/<set>/`, `code/`, `.state/`, `MANIFEST_FETCHED.tsv`, `SHA256SUMS` (196 lines), `LICENCES.md` and `README.md`.

## Checksums

| Check | Rows |
| --- | --- |
| Zip member: CRC32 from the zip central directory equals the manifest and the inflated bytes | 118 |
| Zenodo whole file: MD5 equals the manifest | 15 |
| 10x whole file: size equals the manifest (the 10x server publishes no checksum); SHA-256 recorded | 63 |

SHA-256 of every file is in `SHA256SUMS` and in `MANIFEST_FETCHED.tsv`. For the 63 size-only rows the SHA-256 is a record of what was
fetched, not a comparison with a published value, so it cannot show that the 10x copy equals the 10x original beyond the size.

## Rows that failed

Two rows failed at first and were then fetched.

- Rows 3 (brain_gbm `morphology_focus_0000.ome.tif`) and 9 (breast_5k, same member): in job 2326847 the 10x server answered the tail
  read `Range: bytes=-262144` with HTTP 200 for both, at 01:20:36 and 01:20:41 UTC, in the first seconds of the run. The fetcher treated that as
  permanent and recorded both as failed, as designed: nothing was downloaded. Probing the same URLs from a laptop afterwards returned 206
  every time. The fetcher was changed so that a 200 on a ranged request is retried with backoff (still never read), up to five attempts, and a rerun of the two
  rows in job 2327309 succeeded on the second attempt (1,774,676,015 and 2,124,102,395 bytes, CRC32 matched). The new behaviour has a test,
  seen failing against the previous code (`1 != 5` attempts).

No row is skipped, held or substituted. Nothing from `held.tsv` and no file outside the manifest was fetched.

## Integrity (job 2326849, rerun in job 2327309 after the two rows arrived)

0 failures in 196 rows. Per type: 54 TIFF (every one opens; first page shape, dtype, TIFF resolution tags and the OME PhysicalSize values are in the
`integrity` column; all 54 carry an OME PhysicalSizeX), 50 parquet (footer read with pyarrow, row count and row groups recorded), 39 csv and csv.gz (parsed
fully, equal field count on every row), 30 json and `.xenium` (parsed), 9 zip (central directory opened, offsets inside the file), 8 tar.gz (listed
to the end), 6 CZI (`ZISRAWFILE` header only: no CZI reader is used, so these are not opened as images). Nothing was analysed beyond this.

## Licences

`LICENCES.md` on the archive holds the full text. Zenodo records 20199229, 21713660, 17508360, 15548055 and 15550908: `metadata.license` is
`cc-by-4.0` (read from the Zenodo API on 2026-12-11T01:19Z). 10x files: **not verified from the primary page.** www.10xgenomics.com answered dataset pages
and the terms page with HTTP 429 and a bot-check page ("Vercel Security Checkpoint", "Enable JavaScript to continue") on 2026-12-11T01:14Z, from `curl` and from the
fetch tool, and no bypass was tried. Secondary sources: the SpatialData datasets page (read 2026-12-11) says "The data retains the license of the original
published data." and "If you use the datasets please cite the original sources and double-check their license.", and its table lists CC BY 4.0 for the Visium HD, Visium and
Xenium rows; a web search returned 10x dataset-page snippets stating CC BY 4.0. No source found forbids research use or evaluation. Redistribution of the 10x
files is not settled and is not done. This was the state on the day of the fetch; since 2026-12-12 the per-dataset licence evidence and sample match are in `benchmarks/DATA_SOURCES.tsv` (the owner's audit of saved dataset pages), and a figure made from a dataset is published only where that file says yes.

## Disk

| | Free on the archive (bytes) |
| --- | --- |
| Before (20:15 local, 10 December, when the folder was created) | 4,856,782,782,464 |
| Job 2326847 start (01:20:35 UTC) | 4,847,418,474,496 |
| Job 2326847 end (01:51:02 UTC) | 4,635,769,176,064 |
| After the last job (about 03:57 UTC) | 4,561,517,412,352 |

The fall from 4.857 TB to 4.562 TB (295 GB) is larger than this fetch (194.5 GB) because the other build on the archive was writing at the same time. The floor (free minus file size
minus 100 GB at least 3.5 TB) was never reached and the 400 GB counter was not reached (194.5 GB).

## Sets

| Set | Files | GB | Priority |
| --- | --- | --- | --- |
| brain_gbm | 6 | 7.861 | 1 |
| breast_5k | 6 | 8.146 | 1 |
| breast_rep1 | 6 | 2.094 | 1 |
| breast_rep2 | 6 | 1.848 | 1 |
| cervix_5k | 6 | 6.914 | 1 |
| crc_io | 6 | 2.969 | 1 |
| heart | 6 | 0.817 | 1 |
| liver_cancer | 6 | 1.817 | 1 |
| mouse_colon | 6 | 2.372 | 1 |
| ovary_5k | 6 | 4.778 | 1 |
| prostate_5k | 6 | 3.802 | 1 |
| skin_melanoma_5k | 6 | 1.946 | 1 |
| tonsil_flh | 6 | 4.981 | 1 |
| tonsil_rfh | 6 | 5.251 | 1 |
| crc_P1 | 6 | 9.291 | 1 |
| crc_P2 | 6 | 7.496 | 1 |
| crc_P5 | 6 | 10.418 | 1 |
| hd_Human_Colon_Cancer_P1 | 3 | 12.649 | 1 |
| hd_Human_Colon_Cancer | 3 | 11.161 | 1 |
| hd_Human_Colon_Cancer_P5 | 3 | 14.248 | 1 |
| zenodo_20199229 | 7 | 15.394 | 1 |
| zenodo_21713660 | 1 | 2.228 | 1 |
| kidney_ccrcc | 6 | 4.466 | 2 |
| mouse_femur_formic | 6 | 3.604 | 2 |
| lymph_node_5k | 6 | 3.369 | 2 |
| pancreas_cancer | 6 | 4.476 | 2 |
| hd_Human_Colon_Normal_P3 | 3 | 10.498 | 3 |
| hd_Human_Colon_Normal_P5 | 3 | 13.816 | 3 |
| hd_Mouse_Embryo | 2 | 2.161 | 3 |
| hd_Mouse_Small_Intestine | 2 | 1.670 | 3 |
| hd_Mouse_Kidney | 2 | 2.623 | 3 |
| zenodo_17508360 | 1 | 1.067 | 3 |
| zenodo_17508360_ROI_A1 | 4 | 0.278 | 3 |
| zenodo_17508360_ROI_A2 | 4 | 0.210 | 3 |
| zenodo_17508360_ROI_B1 | 4 | 0.428 | 3 |
| zenodo_17508360_ROI_C1 | 4 | 0.257 | 3 |
| zenodo_20199229_cosmx_S1 | 3 | 0.113 | 3 |
| zenodo_20199229_cosmx_S2 | 3 | 0.111 | 3 |
| zenodo_15548055 | 6 | 5.883 | 3 |
| zenodo_15550908_11 | 2 | 0.293 | 3 |
| zenodo_15550908_12 | 2 | 0.318 | 3 |
| zenodo_15550908_21 | 2 | 0.108 | 3 |
| zenodo_15550908_22 | 2 | 0.093 | 3 |
| zenodo_15550908_23 | 2 | 0.084 | 3 |
| zenodo_15550908_24 | 2 | 0.105 | 3 |

## Jobs

| Job | Name | What | Result |
| --- | --- | --- | --- |
| 2326847 | ttfetch_all | all 196 rows, priority order, 6 connections in total and at most 3 per host | 194 ok, 2 failed (rows 3 and 9, above); run time 1,827 s; exit 1 because of the two |
| 2326849 | ttfetch_integrity | integrity checks and the report files, waited on `ended(2326847)` | 0 failures; 185 s |
| 2327309 | ttfetch_retry | rows 3 and 9, then integrity and report again | both ok at attempt 2; 178 s |

Logs are in `<work>/logs/ttfetch_*`. Before the cluster run the fetcher was exercised on the laptop on 5 manifest rows (ids 2, 24, 96, 175, 186; 127 to 3,490 bytes
of content, one zip tail read each), into a scratch folder that was deleted.

## Rerun

`code/` on the archive holds the exact files that ran (`fetch.py`, `integrity.py`, `manifest.tsv`, `jobs/*.bsub`); the same files are in this folder, committed.
A rerun skips every row already present with the recorded size and mtime, or with a matching recomputed md5 or CRC32:

```
bsub < '<benchmark_archive>/code/jobs/ttfetch_all.bsub'
```

A single row: `fetch.py --manifest code/manifest.tsv --dest <folder> --ids 3,9`. `fetch.py --report` rewrites `MANIFEST_FETCHED.tsv` and `SHA256SUMS`;
`integrity.py --dest <folder>` fills the `integrity` column. The unit test is `python3 benchmarks/fetch/test_fetch.py` (12 tests; standard library only).

## What this does not show

The files are on disk and are what the servers sent, with sizes and (for 133 rows) a published checksum or the zip's own CRC32 matching. Nothing says the
datasets are correct, that a 10x dataset page agrees with the SpatialData page on the licence, or that the CZI files are readable as images.
