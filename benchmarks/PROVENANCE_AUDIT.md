# Provenance audit of the 41 benchmark datasets (the 29 audited on 12 December 2026 and the twelve Untouched rows added afterwards)

Identity and licence are verified separately. Publish = yes needs a licence statement for our exact sample (a page or sample tab), and either a download URL equal to ours or a published checksum equal to the checksum of our retained original file. A software licence does not license data, an article licence does not license deposited files, and GEO having no licence is neither a grant nor a prohibition. The record is `benchmarks/DATA_SOURCES.tsv` (41 rows, 29 columns): 27 publishable and 14 numbers-only (breast_rep2, pancreas_cancer and the twelve Untouched sections, whose licence pages were not read; all twelve are marked `may_publish = no`).

## What was checked

- Owner's browser audit of 12 December 2026, transcribed in `benchmarks/provenance/OWNER_BROWSER_AUDIT.tsv`: every inspected page and each of the seven colorectal sample tabs states "This dataset is licensed under the Creative Commons Attribution 4.0 International (CC BY 4.0) license. 10x citation guidelines available here." Licence https://creativecommons.org/licenses/by/4.0/ ; citation guidelines https://www.10xgenomics.com/support/software/cell-ranger/latest/miscellaneous/cr-citations .
- Earlier owner audit of 26 saved pages (16 exact-identifier rows), kept.
- MD5 of the retained original files (raw output: `benchmarks/provenance/LOCAL_MD5_VERIFICATION.tsv`: 35 files, 26 matched, 4 not matched, 5 not checked), computed on the cluster (LSF job 2336413, `ttval_prov_md5`, 35 files, no download): H&E image and alignment file of the seven colorectal samples, both tonsils, liver cancer, the formic-acid femur, pancreas, breast Rep1 and Rep2, plus the whole `spatial.tar.gz` of the five Visium HD colon sets. Our Xenium outs bundles were fetched as range reads of four members, so the bundle MD5 cannot be checked; that is not a mismatch. Visium HD binned outputs are kept as extracted members and cannot be hashed.
- GEO GSE280318, GSE280314, GSE280315 and GSM8594564 to GSM8594571; Europe PMC full text of PMID 40473992; the GitHub LICENSE.md of 10XGenomics/HumanColonCancer_VisiumHD; the retained `experiment.xenium` of each Xenium section (cells, software, slide, panel).
- Cross-check of the 16 earlier confirmations: for all 29 rows the download prefix ends in the dataset name, every fetched URL starts with it, and the software version in the path equals `analysis_sw_version` in `experiment.xenium`. No inconsistency. The owner's browser file holds no row for these 16, so they have no published MD5 and stay "not checked", not "matched".

## Colorectal publication and adjacency

Oliveira MF, Romero JP, Chung M, Williams SR, Gottscho AD, Gupta A, Pilipauskas SE, Mohabbat S, Raman N, Sukovich DJ, Patterson DM, Visium HD Development Team, Taylor SEB. High-definition spatial transcriptomic profiling of immune cell populations in colorectal cancer. Nat Genet 57(6):1512-1523 (2025), doi:10.1038/s41588-025-02193-3. GEO GSE280318 (Xenium GSE280314, Visium HD GSE280315). Sections are 5 um FFPE, adjacent or near-adjacent within 5 to 10 um across platforms. Patients P1, P2, P3 and P5 link sections across Xenium and Visium HD (`shared_patient_group`: CRC_P1 crc_P1 with hd P1; CRC_P2 crc_P2 with hd_Human_Colon_Cancer, inferred from `benchmarks/DESIGN.md` line 115; CRC_P3 normal P3; CRC_P5 crc_P5 with cancer P5 and normal P5), so these are not independent subjects. The article is CC BY-NC-ND 4.0 for the article only.

## Final counts

| | Before this round | After |
| --- | --- | --- |
| Exact identifier confirmed | 16 | 27 |
| Strong match | 5 | 1 (breast_rep2) |
| Unresolved | 8 | 1 (pancreas_cancer) |
| Publish yes / no | 16 / 13 | 27 / 2 |
| Publish yes / no, with the twelve Untouched rows | | 27 / 14 |

Promoted: the seven colorectal sections, both tonsils, liver cancer and the formic-acid femur. The two others stay numbers only.

## All 29

| dataset | source page | licence evidence | exact identity | linkage | published checksums | local MD5 | derived assets | publish | supporting evidence | limitations |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| brain_gbm | ffpe-human-brain-cancer-data-with-.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | windows | yes | saved page | no published MD5 |
| breast_5k | xenium-prime-ffpe-human-breast-can.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | windows | yes | saved page | no published MD5 |
| breast_rep1 | ffpe-human-breast-with-custom-add-.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | windows | yes | saved page | no published MD5 |
| breast_rep2 | Rep1 page (tentative) | CC BY 4.0, saved page | strong | not shown | none | not checked | windows | no | experiment.xenium Replicate2 | numbers only |
| cervix_5k | xenium-prime-ffpe-human-cervical-c.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | fig6 + windows | yes | saved page | no published MD5 |
| crc_P2 | CRC release page | CC BY 4.0, owner browser (page and tab) | yes | URL equal | H&E, alignment, bundle | matched H&E, alignment; bundle not checkable | windows | yes | GEO GSM, cells | bundle MD5; adjacent sections not independent |
| crc_P5 | CRC release page | CC BY 4.0, owner browser (page and tab) | yes | URL equal | H&E, alignment, bundle | matched H&E, alignment; bundle not checkable | windows | yes | GEO GSM, cells | bundle MD5; adjacent sections not independent |
| crc_io | ffpe-human-colorectal-cancer-data-.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | windows | yes | saved page | no published MD5 |
| heart | human-heart-data-xenium-human-mult.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | windows | yes | saved page | no published MD5 |
| liver_cancer | human-liver-data-xenium-human-mult.. | CC BY 4.0, owner browser | yes | MD5 + cells; URL not preserved | H&E, alignment, bundle | matched H&E, alignment; bundle not checkable | windows | yes | cells, median transcripts | bundle MD5 |
| mouse_colon | fresh-frozen-mouse-colon-with-xeni.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | windows | yes | saved page | no published MD5 |
| ovary_5k | xenium-prime-ffpe-human-ovarian-ca.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | windows | yes | saved page | no published MD5 |
| prostate_5k | xenium-prime-ffpe-human-prostate.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | windows | yes | saved page | no published MD5 |
| skin_melanoma_5k | xenium-prime-ffpe-human-skin.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | windows | yes | saved page | no published MD5 |
| tonsil_flh | human-tonsil-data-xenium-human-mul.. | CC BY 4.0, owner browser | yes | MD5 + cells; URL not preserved | H&E, alignment, bundle | matched H&E, alignment; bundle not checkable | windows | yes | cells, median transcripts | bundle MD5 |
| tonsil_rfh | human-tonsil-data-xenium-human-mul.. | CC BY 4.0, owner browser | yes | MD5 + cells; URL not preserved | H&E, alignment, bundle | matched H&E, alignment; bundle not checkable | windows | yes | cells, median transcripts | bundle MD5 |
| kidney_ccrcc | xenium-protein-ffpe-human-renal-ca.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | windows | yes | saved page | no published MD5 |
| lymph_node_5k | preview-data-xenium-prime-gene-exp.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | windows | yes | saved page | no published MD5 |
| mouse_femur_formic | mouse-bone-data-with-custom-add-on.. | CC BY 4.0, owner browser | yes | MD5 + cells; URL not preserved | H&E, alignment, bundle | matched H&E, alignment; bundle not checkable | windows | yes | cells, median transcripts | bundle MD5 |
| pancreas_cancer | none for our release | none for our release | unresolved | different files from the 2.0.0 candidate | candidate only | not matched | windows | no | cells 190,965 vs 235,099 | numbers only |
| crc_P1 | CRC release page | CC BY 4.0, owner browser (page and tab) | yes | URL equal | H&E, alignment, bundle | matched H&E, alignment; bundle not checkable | npz + windows | yes | GEO GSM, cells | bundle MD5; adjacent sections not independent |
| hd_Human_Colon_Cancer_P1 | CRC release page | CC BY 4.0, owner browser (page and tab) | yes | URL equal | H&E, alignment, spatial | matched H&E, alignment, spatial tar | none | yes | GEO GSM | bundle MD5; adjacent sections not independent |
| hd_Human_Colon_Cancer | visium-hd-cytassist-gene-expressio.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | none | yes | saved page | no published MD5 |
| hd_Human_Colon_Cancer_P5 | CRC release page | CC BY 4.0, owner browser (page and tab) | yes | URL equal | H&E, alignment, spatial | matched H&E, alignment, spatial tar | none | yes | GEO GSM | bundle MD5; adjacent sections not independent |
| hd_Human_Colon_Normal_P3 | CRC release page | CC BY 4.0, owner browser (page and tab) | yes | URL equal | H&E, alignment, spatial | matched H&E, alignment, spatial tar | none | yes | GEO GSM | bundle MD5; adjacent sections not independent |
| hd_Human_Colon_Normal_P5 | CRC release page | CC BY 4.0, owner browser (page and tab) | yes | URL equal | H&E, alignment, spatial | matched H&E, alignment, spatial tar | none | yes | GEO GSM | bundle MD5; adjacent sections not independent |
| hd_Mouse_Embryo | visium-hd-cytassist-gene-expressio.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | none | yes | saved page | no published MD5 |
| hd_Mouse_Kidney | visium-hd-cytassist-gene-expressio.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | none | yes | saved page | no published MD5 |
| hd_Mouse_Small_Intestine | visium-hd-cytassist-gene-expressio.. | CC BY 4.0, saved page | yes | prefix and name | none | not checked | none | yes | saved page | no published MD5 |

"windows" is the scoring-window file of a section; every row also has per-section aggregate numbers. Measured outcomes per dataset: all 11 promoted sets matched on every hashed file (H&E and alignment; HD also `spatial.tar.gz`). Local MD5 of the others: breast_rep1 `fc0d0d38b7c039cc0682e51099f8d841`, breast_rep2 `7084e49c15ffd752929e6f4b416bbf28`, pancreas `4e96596ea13a3d0f6139638b2b90aef4`; none equals a published value.

## Source evidence recorded for the breast page

`xenium-ffpe-human-breast-with-custom-add-on-panel-1-standard` shows only "Tissue sample 1 (IDC)", XOA 1.3.0, an aligned H&E of 4.96 GB (MD5 `223473ea9eb1dd484d170edd31446ab0`) and a 27 GB bundle (`4336013b4efd5479efb4286c21e8d66f`). Its overview says the registered H&E suits regional annotation and may not suit exact subcellular correspondence.

## The nine questions

1. All seven colorectal datasets: yes. Our acquisition URLs equal the sample-tab URLs, the H&E and alignment MD5s equal the published values for all seven, and the four Visium HD `spatial.tar.gz` MD5s equal the published spatial outputs. The Xenium bundles are not checkable.
2. Both tonsils: yes. H&E and alignment MD5s equal the sample-specific values, equal none of the exclusion values, and cells (864,388 and 1,349,620) and median transcripts (60, 50) agree with the page.
3. Liver cancer: yes (H&E and alignment MD5s; 162,628 cells, median 114).
4. Formic-acid femur: yes (H&E and alignment MD5s; 253,560 cells, median 70), not the two EDTA protocols.
5. Pancreas: no. Our files (xenium/1.6.0, H&E 4,060,757,154 bytes, alignment 73 bytes, 190,965 cells, slide 0009465, hMulti panel plus 97 add-on) differ from the licensed 2.0.0 release (H&E 1.97 GB, alignment 127 bytes, 235,099 cells, median 41 transcripts per cell against our 114); neither MD5 matches. H&E pixel dimensions were not read; the sizes already differ by a factor of two. Same specimen is not established. Numbers only.
6. The breast page's Tissue sample 1 is neither Rep1 nor Rep2. Its 4.96 GB H&E and XOA 1.3.0 equal the never-fetched `Xenium_V1_FFPE_Human_Breast_IDC_With_Addon` in `benchmarks/fetch/held.tsv` (4,959,103,411 bytes) by size and version, not by MD5; our Rep1 and Rep2 H&E are 1.43 and 1.25 GB (xenium/1.0.1) and their MD5s differ from the page's.
7. The derived file benchmarks/comparators/dev/indep_crc_P1_nuclei.npz is not distributed with the public repository (derived arrays are distributed only where a figure needs them). It holds 13,039 H&E nucleus centroids (InstanSeg `brightfield_nuclei`, run by `benchmarks/comparators/common/indep_score.py segment` on the crc_P1 H&E image) in 60 windows of 160 um chosen by `choose_windows` from crc_P1's own nucleus boundaries and shipped alignment. Every input is crc_P1 material, now publish = yes, and it carries no pixels, so it could be restored; the InstanSeg model licence was not checked. The scoring-window files of crc_P1, crc_P2, crc_P5, tonsil_flh, tonsil_rfh, liver_cancer and mouse_femur_formic become publish = yes; breast_rep2 and pancreas_cancer stay no, and their two window files are not distributed.
8. Public figures and packaged assets: the only real-pixel assets are those of cervix_5k (publish = yes), `web/dev/data` is synthetic, and the wheel carries code only (`serve/static` is built, untracked). The two window files above are not distributed. The lung datasets used as guards are other public datasets whose licences are not in this record.
9. Two browser actions remain. (a) https://www.10xgenomics.com/datasets/ffpe-human-breast-with-custom-add-on-panel-1-standard : copy the download link or published MD5 of `Xenium_FFPE_Human_Breast_Cancer_Rep2_he_image.ome.tif` (ours `7084e49c15ffd752929e6f4b416bbf28`), the only item that can tie Rep2 to that page. (b) The 10x page whose download link contains `xenium/1.6.0/Xenium_V1_hPancreas_Cancer_Add_on_FFPE` (find it from https://www.10xgenomics.com/datasets by searching Xenium and pancreas): copy its licence sentence and the MD5 of `..._he_image.ome.tif` (ours `4e96596ea13a3d0f6139638b2b90aef4`). Nothing else needs a browser.

## Other datasets used by the benchmark code

No image of them and no dataset file is shipped. Accessions and row counts are from `benchmarks/sets/lung/sections.tsv`; licence is as recorded in `benchmarks/fetch/manifest.tsv`, and "not read" where the manifest has no row.

| accession | platform | rows in sections.tsv | used by | licence |
| --- | --- | --- | --- | --- |
| GSE250346 | Xenium | 13 | `benchmarks/components`, `benchmarks/sets/lung` | not read |
| GSE297945 | Xenium | 2 | `benchmarks/components`, `benchmarks/sets/lung` | not read |
| S-BSST1410 | Visium | 20 | `benchmarks/components`, `benchmarks/sets/lung` | not read |
| Zenodo-14620362 | Visium | 5 | `benchmarks/components`, `benchmarks/sets/lung` | not read |
| E-MTAB-11265 | Visium | 9 | `benchmarks/sets/lung` | not read |
| E-MTAB-11640 | Visium | 14 | `benchmarks/sets/lung` | not read |
| GSE288479 | Visium | 1 | `benchmarks/sets/lung` | not read |
| GSE288607 | Visium | 2 | `benchmarks/sets/lung` | not read |
| GSE288758 | Visium HD | 2 | `benchmarks/sets/lung` | not read |
| GSE312053 | Visium HD | 14 | `benchmarks/sets/lung` | not read |
| GSE315411 | Xenium | 5 | `benchmarks/sets/lung` | not read |
| STHELAR | Xenium | 2 | `benchmarks/sets/lung` | not read |
| zenodo_20199229 (CosMx slides S1, S2) | CosMx | 2 | `benchmarks/comparators` | CC BY 4.0 (Zenodo record), per the manifest |
