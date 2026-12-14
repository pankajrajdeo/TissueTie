# Benchmark design: aligning tissue images to spatial molecular data

Written 10 December 2026 and corrected the same day after an independent review. Every fact was read from a repository page, a file listing, an API reply or a paper on
that day. No dataset or model file was downloaded: the only reads of data hosts were HTTP HEAD requests, zip central
directories, and a 4-byte range read of each of three gzip trailers. Sizes are bytes as the source lists them; where a
size came from an HTTP header on a public file (the 10x Genomics files) it is marked. Anything not read is marked
**unverified**. No dataset in this document is fetched until the owner says yes (repository rule); the fetch list is
`benchmarks/fetch/manifest.tsv`, with a budget in section 7.

## 1. What the benchmark must support

A tool paper claims four things, so the benchmark has four jobs:

1. The tool aligns real image and molecular pairs from several tissues and platforms to within a stated error in
   micrometres, and says how that compares with other tools run on the same inputs.
2. The tool recovers a known transform that was planted on real data (flip, rotation, scale, offset, crop, smooth
   warp), including when the starting frame is badly wrong.
3. The tool's own tier means what it says: a section it passes is accurate and a section it fails is not (false pass and
   false fail rates, with intervals).
4. Public paired datasets are not always aligned as well as their authors assume, and the tool can say by how much.

The unit of every test is the section, and sections are clustered by tissue block and study. Cells, spots and tiles are
never independent samples. Where a source marks subjects as held out, test or replication, their molecular values are
not read; alignment uses positions and images only.

## 2. Existing benchmarks

Read 10 December 2026. Sizes are as the source states them; "unverified" means no page I could read gave it.

| | ANHIR | ACROBAT | HyReCo |
| --- | --- | --- | --- |
| Pairs | 481 pairs (230 training, 251 test) from 49 sets of 3 to 9 consecutive sections, 355 images, 18 stains, 8 datasets | H&E to IHC (ER, PGR, HER2, KI67) from the same tumour block; 4,212 whole slides from 1,153 patients; the 2023 round added IHC to IHC pairs and unseen stains | 9 cases of 4 consecutive sections (H&E, CD8, CD45, Ki67) plus a re-stained H&E to PHH3 pair each, and 54 further re-stained pairs |
| Tissues | Mouse lung lesions, lung lobes, mammary glands, kidney; human colon (20 sets), gastric (9), breast (5), kidney (5) | Human primary breast cancer | Human tissue, type not stated in the sources read |
| Ground truth | Manual landmarks, about 86 per image on average, 9 annotators, each image annotated by at least 2; test landmarks are held on the server | Manual landmarks placed at 40X; validation 50 per pair by one annotator; test by two annotators in two phases; target landmarks on validation and test are secret; test scoring only on request | Manual landmarks checked by two researchers: 11 to 19 per section in the first subset (690 in all), 2,303 in the 54 further pairs. Inter-observer error 0.57 +- 0.36 um same section and 1.1 +- 0.6 um consecutive sections |
| Metric | rTRE (landmark error divided by the target image diagonal); median per pair; robustness is the share of landmarks whose error fell below the starting error | Distance in um, averaged over annotators, 90th percentile per pair; median (2022) or mean (2023) over pairs | Median TRE in um over landmarks and pairs; no official server or ranking |
| Size on disk | **Unverified** (the download page refused automated reads). Scales offered 100, 50, 25, 10 and 5 percent; "medium" (about 25 percent, 8k to 16k pixels) is the evaluated size | 448.6 GiB on the Swedish national data service in 17 files: training parts 71.47, 70.59, 75.91, 71.63, 69.09 GB, validation 21.79 GB, test 68.11 GB. Released already reduced to 10X (about 0.92 um per pixel) from 10.13 TB at 40X | Three zip files: 233.36, 273.73 and 232.58 GB (739.67 GB). Top level about 0.24 um per pixel |
| Download and access | grand-challenge.org: accept the licence, register and join, then download; per-file layout unverified | Direct download of each zip, no login, with checksum lists; the organisers recommend the CSC mirror because the Swedish route was reported to deliver corrupted files | IEEE DataPort, free account login required; three zips |
| Licence | CC BY-NC-SA (the link points to version 2.0) | CC BY 4.0 | Inconsistent: title and paper say CC BY-SA 4.0, the licence field links CC BY 4.0 |
| Live scoring | The FAQ says submissions were re-opened for new participants; live status not testable | Validation landmark submission described as available; test scoring on request, at most one per algorithm per four months (page banner dated July 2026) | None |

Sources: https://pmc.ncbi.nlm.nih.gov/articles/PMC7584382/ ; https://anhir.grand-challenge.org/Data/ ;
https://anhir.grand-challenge.org/Performance_Metrics/ ; https://anhir.grand-challenge.org/FAQ/ ;
https://acrobat.grand-challenge.org/data/ ; https://acrobat.grand-challenge.org/evaluation-ranking-and-prizes/ ;
https://researchdata.se/en/catalogue/dataset/2022-190-1 ; https://arxiv.org/pdf/2211.13621 ;
https://ieee-dataport.org/open-access/hyreco-hybrid-re-stained-and-consecutive-histological-serial-sections-cc-sa-40 ;
https://arxiv.org/pdf/2106.13150v2 .

Other sets looked at: Learn2Reg lists CT, MR, ultrasound and OASIS tasks and no histology task
(https://learn2reg.grand-challenge.org/Datasets/). PLISM (Figshare+, CC BY 4.0) is a registered multi-scanner,
multi-stain set with no released landmarks, so it is not a registration benchmark
(https://pmc.ncbi.nlm.nih.gov/articles/PMC10991301/).

Not fetched: ANHIR needs an account and joining the challenge, and ACROBAT's hidden target landmarks are scored only by
submission to a grand-challenge.org leaderboard (account again); HyReCo is 739.67 GB behind an IEEE login. The owner has
offered no account. They stay in this table as context and as the definitions of the metrics used in section 5.

**Is there a public benchmark of H&E against Visium, Visium HD, Xenium, CosMx or MERFISH with landmark ground truth?**
Partly, for Xenium only. PHARAOH's repository publishes a benchmark that scores target registration error in
micrometres at landmarks annotated by 10x Genomics (eight DAPI to H&E pairs for Xenium colorectal P1; five more
datasets in its `xenium_keypoints` folder), and its released transforms for 19 further datasets that carry a 10x matrix
(https://github.com/yaosicong1999/PHARAOH, `manuscript_results/`); the five further landmark datasets are colorectal P2 and P5, a kidney clear cell RCC and two mouse brain releases. histoalign publishes per-section nucleus-offset
results for 33 public 10x Xenium sections, 14 of them shared with PHARAOH
(https://github.com/murti-abhishek/histoalign, `benchmarks/`). Neither deposits hand landmarks placed by independent
observers, neither covers Visium, Visium HD or CosMx images, and the landmark counts are small. Other papers placed
landmarks and did not deposit them in what I read: 155 manual landmarks between Xenium and Visium H&E in one breast study
(https://www.nature.com/articles/s41467-023-43600-9, count not re-read), and 60 landmarks on six CosMx sections in a
2026 preprint (https://pmc.ncbi.nlm.nih.gov/articles/PMC13640557/, code and data location not stated). A 2026 preprint
benchmarks 15 methods on spatial transcriptomics alignment with simulated known coordinates but between sections of
expression data, not H&E (https://pmc.ncbi.nlm.nih.gov/articles/PMC13826488/). A mouse spleen study (SpatialBench,
https://api.biorxiv.org/details/biorxiv/10.64898/2026.04.29.721531) has Visium HD, Xenium and MERSCOPE data; its full text
could not be read, so its registration method, landmarks and accessions are **unverified**. So the benchmark built here
would be the first public one with independently placed landmarks, across several tissues, with Visium HD as well as
Xenium, to the extent a web search can show; for Xenium it extends and does not replace PHARAOH's and histoalign's.

Why this matters: the histology benchmarks above test image to image registration on one modality pair. They do not
test the case that matters here: a fluorescent or positional molecular frame against H&E, with the molecular side
giving no stain.

## 3. Candidate paired datasets

The sets cleared for fetching are listed file by file in `benchmarks/fetch/manifest.tsv` (196 rows, 194.5 GB; columns
set, source URL, member path, bytes, checksum, licence, use, truth, priority, running total). The sets not cleared are in
`benchmarks/fetch/held.tsv` (35 rows) with the reason each is held and what would clear it. Every whole-file size in the
manifest (78 files) was re-read by HTTP HEAD on 10 December 2026 and matches; member sizes come from the zip central
directories, read with range requests of at most 24 MB per zip. "10x file server" means `cf.10xgenomics.com`. The CC BY
4.0 licence of the 10x files comes from the SpatialData datasets page and search snippets: the 10x dataset pages refused
automated reads, so it is rechecked at fetch.

Not eligible and not proposed: HEST-1k, IGNITE, Zenodo 15512151, CLWD, HuBMAP, SenNet sets needing a login, HTAN
sets, spora, STAS_CSU, E-MTAB-17055, anything gated, by application or by author request, TCGA frozen sections.
Already held on the archive and not re-proposed: S-BSST1410 (20 Visium sections, authors' alignment JSON),
Zenodo 14620362 (5 Visium sections, Loupe JSON), E-MTAB-11640 and E-MTAB-11265 (Visium, Space Ranger outputs),
GSE315411 (Xenium, supplied H&E keypoints), GSE250346 (45 Xenium sections with DAPI and separately scanned H&E),
GSE288758 (Visium HD), GSE288479 (Visium, cropped H&E), GSE297945 (Xenium, adjacent-section H&E), STHELAR lung
(Xenium as SpatialData).

### 3.1 What each platform really supplies

| Platform | What the tool receives in the cleared sets | What does not exist in them |
| --- | --- | --- |
| Xenium | The H&E as OME-TIFF; the DAPI morphology image (`morphology_focus`, channel 0); cell centroids and nucleus polygons; the pixel size from `experiment.xenium` | No hand landmarks, except the 10x landmark files for colorectal P1, P2, P5 and the authors' keypoints in Zenodo 21713660 |
| Visium HD | The full-resolution H&E (`tissue_image.btf`); the Space Ranger `spatial` folder (positions, scale factors, hires image); the Loupe alignment JSON | The mouse sets publish no alignment JSON (HTTP 403 on the file name used by the human sets); no hand landmark between an image and a spot grid exists |
| Visium and CytAssist (Zenodo 17999961) | Not cleared: the zips hold a hires or CytAssist reference image of a few thousand pixels, not the slide image | A full-resolution image |
| Visium HD in Zenodo 17999961 | Not cleared: the `spatial` folder holds a 24.6 MB CytAssist image and a 43 MB hires PNG; most of each zip is binned output | A full-resolution image |
| CosMx | Cell polygons, metadata and FOV positions only, so the molecular frame is a rasterised cell-density map; the adjacent-section H&E is a separate file | A morphology image (none ships in either Zenodo set) and any answer; which H&E pairs with which slide is **unverified** |
| MERFISH, MERSCOPE, Stereo-seq | Not covered | No open, ungated set with an H&E was found; SpatialBench has a MERSCOPE arm but its full text could not be read, so whether that arm has a same-section H&E is **unverified** |

### 3.2 Cleared sets

| Group | Tissue and platform | Sections | Cleared files (bytes in `manifest.tsv`) | GB | Licence | Truth | Priority |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A. Xenium sections shared by PHARAOH's benchmark and histoalign's table | Brain GBM, breast 5K, breast IDC Rep1 and Rep2, cervix 5K, colorectal (IO panel), heart, liver cancer, mouse colon, ovary 5K, prostate 5K, skin melanoma 5K, tonsil FLH and RFH | 14 | Per section: `he_image.ome.tif`, `he_imagealignment.csv`, and four members of `outs.zip` by range read (DAPI image, `nucleus_boundaries.parquet`, `cells.parquet`, `experiment.xenium`) | 55.6 | CC BY 4.0, source page unread | Vendor matrix (G1); the breast replicates only after the mirroring check | 1 |
| B. Xenium colorectal P1, P2, P5 (add-on panel, 2.0.0) | Human colorectal cancer | 3 | As in A; the CSVs are the 10x landmark files of 638, 640 and 1,971 bytes | 27.2 | as A | Landmark files (G1 landmarks) | 1 |
| C. Xenium sections chosen for difficulty | Kidney clear cell RCC with protein panel (4.0.0), mouse femur formic-acid decalcified, reactive lymph node 5K, pancreatic cancer add-on (1.6.0) | 4 | As in A | 15.9 | as A | Vendor matrix | 2 |
| D. Visium HD colorectal P1, P2, P5 | Human colorectal cancer | 3 | `tissue_image.btf`, `spatial.tar.gz`, `alignment_file.json` each (P2 is the dataset the 10x site names `Visium_HD_Human_Colon_Cancer`; its image is the size of P2's) | 38.1 | as A | Loupe JSON | 1 |
| E. Other Visium HD | Normal colon P3 and P5; mouse embryo, small intestine, kidney | 5 | `tissue_image.btf`, `spatial.tar.gz`, and the JSON for the two human sets | 30.8 | as A | Loupe JSON for P3, P5 only | 3 |
| F. Zenodo 20199229 | Six tumours on Xenium: lung, breast, colorectal, ovarian, bladder, lymphoma | 6 | `images_HE.zip` (`xenium/` 6 same-section and `consecutive/` 7 adjacent-section H&E), six `xenium_*` zips whole | 15.4 | CC BY 4.0 (record) | None; hand landmarks (G3) | 1 for images, colorectal, breast, lung; 2 for the rest |
| G. Zenodo 21713660 | Cores named hcc, non_tumour, tonsil and hca; Xenium, COMET, H&E on one section | 4 cores | `UnumLocalia.zip` whole; each core carries `keypoints_he.csv` and `matrix_he.csv` | 2.2 | CC BY 4.0 (record) | Authors' keypoints and matrix (G1 landmarks) | 1 |
| H. Zenodo 17508360 | Human tissue, organ not stated; one post-run H&E over four regions | 4 regions | `Post-Xenium_HE.zip` whole; four members per region from each ROI zip by range read | 2.2 | CC BY 4.0 (record) | None | 3 |
| I. Position-only CosMx | Human colon and lymph node (Zenodo 15548055 and 15550908); two CosMx slides (Zenodo 20199229) | 6 sections and 2 slides | Six adjacent-section `.czi` H&E; polygons and positions of each section by range read; polygons, metadata and FOV positions of the two slides | 7.1 | CC BY 4.0 (records) | None | 3 |

Overlap with the published harnesses, read from their repositories on 10 December 2026:

- PHARAOH's benchmark (`manuscript_results/pharaoh/index.csv`). Its `xenium_keypoints` folder names six registrations: colorectal
  P1, P2, P5, kidney clear cell RCC and two mouse brain releases; four of them are cleared (B and kidney in C). Its
  `xenium_matrix` folder names 19 datasets with a 10x matrix; 14 are in group A. Of the other five (bone marrow, a human
  femur, a lung cancer, a skin non-diseased section and a pancreatic ductal adenocarcinoma), whether the pancreas
  dataset is the cleared pancreatic add-on section is **unverified**. Its `xenium_experimental` datasets are not public
  and are not used.
- histoalign's 33 public 10x Xenium sections (`benchmarks/`). 18 are cleared: the 14 of group A (the 14 it shares with
  PHARAOH) and the four of group C. The other 15 are in `held.tsv`, 12 with an alignment file and three
  (breast IDC, IDC with add-on, ILC) that ship an image already in the Xenium frame and no alignment.
- ACCREDIT's 16 samples: the accessions are in a supplementary table that was not read, so overlap is **unverified**; by
  tissue it names colorectal, kidney, pancreas, skin, heart, human lung, prostate, breast Rep1 and Rep2, cervical, lung
  5K, ovary, mouse brain, bone marrow and liver.

Hence results on group A and on colorectal P1 can be set beside published numbers from PHARAOH and histoalign on the same
files, and the harness check in T6 uses exactly those sections.

### 3.3 Held

Rows not cleared are in `benchmarks/fetch/held.tsv`. The main groups and reasons:

| Held | Reason |
| --- | --- |
| Zenodo 17999961 Visium HD (five zips), CytAssist and Visium zips | No full-resolution slide image; the input contract cannot be met |
| Zenodo 20199229 whole CosMx zips (transcript tables), Zenodo 15550908 whole flat-file zips | Transcript and count tables are not needed; the polygons are cleared by range read |
| GEO GSE280318 and GSE280314 | The Xenium H&E, the three alignment CSVs and the Visium HD images are the same files as on the 10x file server: the gzip trailers of the three CSVs give uncompressed sizes of 638, 640 and 1,971 bytes, equal to the 10x copies, the gzipped H&E sizes are within 0.011 percent of the raw ones, and the gzipped Visium HD images are 53 to 58 percent of the raw size (consistent with compression; byte equality is not checked); GEO states no licence; the 10x copies need no decompression |
| 15 further Xenium sections on histoalign's list | Not needed for the budget; same recipe |
| ACROBAT validation, ANHIR | Scoring needs a grand-challenge account that the owner has not offered |
| HyReCo | 739.67 GB against a 400 GB cap |
| Zenodo 4739739, E-MTAB-11114 | Hires image only |
| Zenodo 18917100, 21265453, 16995699, 21873496, 15367950; Bruker CosMx pancreas; Vizgen MERSCOPE; GSE344378; further 10x Visium HD and Xenium preview sets | Image content or access unverified, gated or private |

Documented bad or difficult alignments, for the hard stratum:

| Case | What is documented | Source |
| --- | --- | --- |
| Xenium breast Rep1 and Rep2 | The released H&E is mirrored relative to the DAPI; every method in PHARAOH's benchmark received it flipped | https://github.com/yaosicong1999/PHARAOH |
| Xenium breast IDC with add-on | The published alignment CSV belongs to a different H&E scan, about 6 mm from the image served | https://raw.githubusercontent.com/murti-abhishek/histoalign/main/benchmarks/README.md |
| Mouse femur, formic-acid decalcified; reactive lymph node 5K | 10x's alignment at chance level in 341 of 353 squares and 168 of 916 squares | histoalign benchmark tables |
| Held set Zenodo 14620362 | Supplied positions were 607 to 844 um from the registered placement; the Loupe JSON within 2.6 to 25.0 um of it (our own measurement) | the development notes, not distributed |
| A post-Xenium H&E report | An offset from incomplete registration reduced the transcripts counted downstream | https://asoc.ucalgary.ca/NEWS/202504/offset.html |
| A 2025 preprint on tertiary lymphoid structures | One lung slice and one kidney slice were excluded because of misalignment between expression and morphology; whether the data are public is **unverified** | https://www.medrxiv.org/content/10.1101/2025.02.09.25321567 |
| Vendor KB and a forum thread | Fiducials misaligned in the web summary; manual alignment failing for Visium HD | https://kb.10xgenomics.com/s/article/360059388512-The-fiducials-are-misaligned-in-my-web-summary-how-can-I-fix-this ; https://forum.image.sc/t/cytassist-manual-alignment-failing-for-visium-hd-and-spaceranger-count/109493 |
| The Xenium breast study with BigWarp | The authors used a non-linear registration, so the shipped matrix is an approximation | https://www.nature.com/articles/s41467-023-43600-9 |

## 4. Ground truth

Four kinds of truth, kept apart in every table.

**G1, the authors' own file.** Loupe alignment JSON, Xenium Explorer `_imagealignment.csv` or keypoints, an authors'
transform matrix, or the Space Ranger fiducial image and scale factors. It is an independent answer, not a true one. It
is a candidate, measured like any other, and it is audited before it is used as truth:

- Mirroring check. For every Xenium section the hematoxylin channel of the H&E is correlated with the DAPI image at low
  resolution in all eight orientations (four rotations, with and without a mirror). The shipped file is used as truth
  only in the orientation the check supports. PHARAOH's repository states that the released H&E of the two Xenium breast
  replicates (Rep1, Rep2) is mirrored relative to the DAPI and that every method in its benchmark received the H&E
  flipped vertically; those two sections are used only after this check and are otherwise held.
- Wrong-scan check. histoalign reports that the alignment CSV 10x publishes for the IDC with add-on breast section
  belongs to a different H&E scan, about 6 mm from the image served, and that three older breast sections ship an H&E
  already resampled into the Xenium frame with an identity matrix. Such sections are held, not scored.
- Size of the answer. histoalign measures 10x's shipped alignments at a median nucleus offset of 0.63 um over 33
  sections and at chance level in 341 of 353 squares on a formic-acid-decalcified femur. A shipped matrix is therefore
  good to about a micrometre on easy tissue and can be wrong on hard tissue.
- Landmark files. For Xenium colorectal P1, P2 and P5 the 10x file server carries `he_imagealignment.csv` files of 638,
  640 and 1,971 bytes (HEAD read 10 December 2026); PHARAOH's benchmark scores P1 on eight DAPI-to-H&E landmark pairs from
  that file (its manifest: kind `landmarks`, 8 points). These are the truth for the three sections. The GEO copies
  (GSE280318) are the same three files gzipped: their 417, 418 and 1,096 byte sizes are compressed sizes, and the gzip
  trailer read by a 4-byte range request gives uncompressed sizes of 638, 640 and 1,971 bytes, equal to the 10x copies.
  The review that preceded this design called them different files; that was a comparison of compressed with uncompressed
  sizes and is withdrawn. Byte-for-byte equality is not checked, because no file is downloaded before the owner's yes.

Sets with G1: Xenium colorectal P1, P2 and P5, kidney, pancreas and the 10x matrix sets of section 3; 10x Visium HD
colorectal P1, P2, P5 (Loupe alignment JSON, 118 to 119 kB each); Zenodo 21713660; the sets already
held on the archive.

**G2, planted transforms on real images.** Take a pair whose G1 answer has been measured to agree with hand landmarks
within the threshold (so the base alignment is trusted), then apply a known transform to one side. The exact truth is
the planted transform composed with the base alignment, so recovery error is measured against it without error.
Planted conditions, each with three fixed random seeds, recorded in the set's manifest, never shown to the tool:

| Condition | Settings |
| --- | --- |
| Identity | No change; the tool must not move a correct alignment (false-move rate) |
| Offset | 50, 200 and 1,000 um in a random direction |
| Rotation | 5, 30, 90 and 180 degrees, and a random angle |
| Flip | Horizontal, vertical, and each with the four 90 degree rotations (the eight dihedral cases) |
| Scale | 0.8 and 1.25 |
| Crop | Keep 70 percent and 50 percent of the tissue area on one side |
| Smooth warp | Thin-plate spline from a 4 by 4 control grid, largest displacement 10, 25 and 50 um |
| Combined | Random rotation, flip, offset and warp of 25 um together |

What G2 does not show: staining differences, tears, folds and missing tissue between real sections. It tests the
search, the measurement and the tiers, not biology. Its known weaknesses, which the paper must state: a planted family
that matches the tool's own model family (a planted thin-plate spline recovered by a thin-plate spline) is easy; success
in the easy conditions is near 100 percent and uninformative; the base alignment must be better than the smallest
planted size; and runs on the same base section are not independent (seeds and conditions are clustered by base
section). Resampling adds interpolation error, which is measured by planting and then undoing a transform with no tool
in between. G2 is an accepted stress test, not an accuracy benchmark; serial-section work that distorts real data
digitally calls such distortions artificial
(https://boris.unibe.ch/160453/1/Lobachev_Evaluating_registrations_of_serial_sections_with_distortions_of_the_ground_truths.pdf).

**G3, hand-placed landmarks, as the last resort.** Used where no G1 exists: the six Zenodo 20199229 Xenium sections and
the four Zenodo 17508360 regions. Protocol: 40 landmarks per section, chosen on a stratified grid over the tissue so
that no region is empty; on same-section pairs a landmark is an isolated nucleus centroid or a sharp structural corner,
on adjacent sections a tissue-level structure (lumen, vessel branch, tissue corner). Two observers place all landmarks
independently in the same viewer, blind to each other and to any tool output; the display resolution is recorded.
One observer repeats 25 percent of the sections two weeks later. Observer error is the root mean square distance between
observers' positions for the same landmark, reported per platform; it is the floor, and no claim is made below it.
Landmarks where the two observers disagree by more than three times the median observer error are excluded from scoring
and counted (ACROBAT excludes pairs with annotator disagreement above 115 um at its scale; the rule is the same, the
threshold is ours). The landmarks are split at random per section into a fit half and a held-out half; the held-out
half scores every tool, and the spread over 100 random splits is reported. With 10 sections that is 400 landmarks per
observer, 800 in all, plus about 100 repeats. For comparison, ANHIR averages about 86 landmarks per image with at least
two annotators, ACROBAT 49 per pair with 13 annotators (two on the test pairs), HyReCo 11 to 19 per section, and the 10x
files for Xenium 8 per section.

**G4, naturally failing sections.** Planted failures cannot calibrate a tier alone, because real failures look
different. The set includes sections that other groups have published as hard, with the evidence that each is hard:
the formic-acid mouse femur (10x's alignment at chance in 341 of 353 squares, histoalign), the reactive lymph node 5K
(168 of 916 squares at chance), the two Xenium breast replicates (mirrored H&E, PHARAOH repository; VALIS quality score
0.34 and 0.19 against 0.75 for ACCREDIT in ACCREDIT's own CSV), the post-Xenium H&E that covers four regions (Zenodo
17508360, no answer shipped), and the Visium sections of Zenodo 14620362 already held on the archive, whose supplied positions are 607 to 844 um from the
registered placement (our own measurement). For these the label is either a G3 hand-landmark
result or a disagreement of at least two independent methods with the shipped answer by more than 25 um, confirmed by
a person looking at the overlay. A false-pass bound that rests only on planted failures is stated as such.

For Visium and Visium HD a hand landmark between H&E and the spot grid does not exist, so truth is the fiducial frame in
the Space Ranger image (for the vendor answer) and the Loupe JSON as G1. A spot-level check that needs no molecular
values: the tissue boundary in the image against the positions of spots called in tissue by the vendor's own file.
Space Ranger 4.0 and later add a UMI-based translation refinement of at most 20 um to the Visium HD placement
(https://www.10xgenomics.com/support/software/space-ranger/4.0/algorithms-overview/image-processing); the version that
produced each Loupe file is recorded, because the shipped position may already include it.

## 5. Tasks and metrics

| Task | Question | Sets | Truth | Metrics |
| --- | --- | --- | --- | --- |
| T1 Agreement | Does the tool's proposal agree with the authors' file, and how far apart are they? | Every set with G1 | G1, measured against G3 on a subset | Median and 90th percentile displacement between the two transforms over 1,000 points inside the tissue mask, in um |
| T2 Planted recovery | Does the tool recover a known transform? | About 20 base sections with trusted answers | G2 | Median and 90th percentile recovery error over the same grid; success rate at each threshold; success against the size of the planted perturbation (robustness curve); false-move rate on identity |
| T3 Landmark error | How large is the error on real pairs with no answer? | Sets with G3, and the 10x landmark sets | G3 held-out half; 10x landmarks | Target registration error (distance between the mapped and the true landmark) in um: median and 90th percentile per section, then across sections with a cluster bootstrap over tissue blocks; share of sections under each threshold; ANHIR's robustness (share of landmarks whose error fell below the starting error) |
| T4 Tier calibration | Is the tool's tier right? | T2, T3 and G4 | True error against the threshold | False-pass rate (tier accepts, truth fails) and false-fail rate (tier rejects, truth passes), Clopper-Pearson intervals, reported separately for planted failures and for natural failures; reliability plot of the reported residual against the true error |
| T5 Cost | What does a result cost? | All | Not applicable | Wall time, peak memory, share of sections that go to a person, person-minutes per reviewed section |
| T6 Harness check | Does our run of other tools reproduce the numbers their authors published on the same public files? | Xenium colorectal P1 with the 10x landmarks; the 14 sections shared by PHARAOH and histoalign | Published numbers | Our median TRE on P1 for VALIS, VoltRon, DeeperHistReg and PHARAOH against the figures in PHARAOH's repository (PHARAOH 0.51 um; VoltRon 1.64, DeeperHistReg 2.08, VALIS 1.74 um for each tool's best configuration); our nucleus offset on the 14 shared sections against histoalign's published table. A comparator that does not reproduce within the published spread is reported as not reproduced, not tuned |
| T7 Audit | How far is the shipped alignment from the measured one across many public sets? | Section 8 | The tool's measured alignment, validated on T3 | Share of sections whose shipped answer is off by more than each threshold, with an interval |

ACROBAT and ANHIR are not used for a harness check: scoring ACROBAT's hidden landmarks needs a submission through a
grand-challenge.org account, ANHIR needs an account and joining the challenge, and neither has been offered.

**Failed runs.** A run that crashes, runs out of memory, times out or returns no transform is scored as its starting
error, as ANHIR does ("all missing or incomplete registrations ... are considered to have the initial rTRE") and as
ACROBAT does (missing landmarks take the unregistered coordinates), and is counted and reported as a failure beside the
error. A tool is never reported on the sections it succeeded on alone.

**Secondary metrics.** So that numbers can sit beside those other groups publish, each of these is reported, labelled
by what it is independent of:

| Metric | Source of the definition | Independent of the fit? | Label |
| --- | --- | --- | --- |
| Target registration error at the 10x landmarks (um) | PHARAOH benchmark | Yes for tools that do not read the landmark file; eight points per section, so coarse | independent, small n |
| Nucleus offset: Xenium nucleus centroids matched to H&E hematoxylin nuclei within 3 um, median per 200 um square, with a chance control | histoalign | Independent of histoalign's mutual-information objective; **not independent for any tool that matches nuclei in its fit**, which includes this tool's nucleus-density proposer, PHARAOH and histoalign | circular for nucleus-based tools; same nuclei for all tools |
| Composite quality score (tissue and boundary Dice, Hausdorff, ORB inlier ratio, mutual information) | ACCREDIT | No: it is ACCREDIT's own decision rule | circular for ACCREDIT; reference-free for all |
| Rank of the per-image median relative error, relative TRE (error over image diagonal) | ANHIR | Yes | used only where landmarks exist |

**Statistics.** The unit is the section; sections are clustered by study and tissue block. Paired comparisons between two
tools use the per-section difference with a Wilcoxon signed-rank test over sections (as histoalign does for its 14 shared
sections) and a cluster bootstrap interval for the median difference; many comparisons are corrected by Holm's method.
Rankings use ANHIR's mean rank of per-section median error. Intervals are reported for every rate. With 21 Xenium
sections from 10x, the smallest detectable paired median difference is stated with each comparison, not left implied.

Success thresholds are design choices, fixed before any result: 5 um (about a nucleus), 10 um, 25 um, 50 um. How they
relate to a Visium spot diameter is a vendor documentation fact that was not re-read here (**unverified**), so it is not
used to set them.

The false-pass bound needs enough truly bad cases: with zero false passes observed, an upper 95 percent bound of 5
percent needs 59 truly bad sections, and 2 percent needs 149 (from (0.95)^n below 0.05 and (0.98)^n below 0.05). Real
bad sections are rare, so the bad cases come mostly from G2 and the natural failures of G4 are reported on their own
with their own, wider interval.

## 6. Comparators

Each runs in its own environment, never imported into the library, on the same converted inputs, with parameters fixed
before the first run and stored with the results. Running a tool in a separate process for a published comparison does
not make it a dependency; the licence rows say what each licence asks of us when we only run it and publish numbers.
The scoring script is ours and shared; no tool scores itself. Tools that use landmarks (only SpatialData) get the fit
half and are scored on the held-out half. A run that fails is scored at the starting error (section 5).

Common input contract: the H&E as a pyramidal OME-TIFF with the pixel size recorded; the molecular side as the DAPI or
morphology image (Xenium), the Space Ranger reference image (Visium HD), a rasterised cell-density map (CosMx, which
ships no image), or the other section's H&E (adjacent case). Common output: a 3 by 3 matrix, or a matrix with a
displacement field, and the mapped landmark set.

| Comparator | Install route | Licence (code; weights) | May we run it for a comparison | Likely reasons it fails on the cluster |
| --- | --- | --- | --- | --- |
| PHARAOH 5.0 | Conda environment from its repository, Python 3.10, CPU, `libvips` from conda-forge; command line, not the PyQt5 GUI | Penn Software licence (LICENSE read 10 December 2026): non-profit research use, copy and modify for that purpose; no distribution to commercial third parties without Penn's written approval | Comparison only, as a separate process, for internal research and published numbers; no code, outputs or weights in the repository or a release; the owner confirms the licence reading before the first run | Authors tested macOS and Windows, not Linux; a manual window opens when Stage 2 fails unless the batch queue is used; conda fetches go through the proxy |
| VoltRon | R package 0.4.0 from its repository or Bioconductor route; needs OpenCV 4.8 or newer as a system library | MIT | Yes; automatic OpenCV registration is run, not the Shiny app | R environment on the cluster; OpenCV version; automation fails with very different orientation, scale and intensity (OSTA chapter) |
| palom | From its repository (`labsyspharm/palom`); coarse ORB and RANSAC affine, then block-wise shifts | MIT | Yes | Large images need the pyramidal OME-TIFF; affine output only |
| histoalign | From its repository; alpha 0.1.0.dev0; Xenium only | MIT | Yes, on Xenium same-section sets only | Alpha software; Xenium input only; its nucleus-offset check is also a secondary metric here, so scores for it are circular (section 5) |
| Plain SimpleITK baseline | Our own script, not a tool: Mattes mutual-information Euler then affine then optional B-spline fit on the same converted hematoxylin and DAPI images, fixed parameters | Apache-2.0 (SimpleITK, as listed in `docs/LANDSCAPE.md`) | Yes | CPU; fails without a good starting frame, which is the point of the baseline |
| VALIS | `pip install valis-wsi` 1.2.0 or its Docker image; needs a JDK, `JAVA_HOME`, Maven and libvips 8.11 or newer; Python 3.9 or newer; pins `numpy<2`, `torch>=2.7.1`, `opencv-contrib-python-headless==4.9.0.80` | MIT; none by default | Yes | Bio-Formats jars may be fetched at first run (not confirmed), so stage the environment and jars on shared storage; the Docker example asks for `--memory=20g`; PHARAOH's paper reports VALIS ran out of memory on CosMx and failed on some Xenium data |
| ITK-elastix | `pip install itk-elastix` 0.25.4, Python 3.10 or newer | Apache-2.0; none | Yes | CPU, multithreaded; whole-slide scale means a downsampled level, which limits accuracy |
| wsireg | `pip install wsireg` 0.3.10 (4 Jul 2024); needs `itk-elastix`; README expects OME-TIFF made with `bioformats2raw` and `raw2ometiff` | MIT; none | Yes | Last release mid 2024, so pins may clash with current numpy or pydantic (**unverified**); the converter step needs a JVM |
| STalign | `pip install git+https://github.com/JEFworks-Lab/STalign`; a C++17 compiler is optional | **GPL-3.0**; none | Yes, as a separate process; no code is copied or linked | Needs a sensible starting frame, so it is run with the unaltered frame and with the tool's proposal as start, and both are reported |
| DeeperHistReg and RegWSI | `pip install deeperhistreg` 1.0.1; weights folder on a Google Drive; Docker image with `--gpus all` | CC-BY-SA, GPLv3 classifier, conflicting (see `docs/LANDSCAPE.md`); SuperPoint and SuperGlue "non-commercial, research use only"; weights licence not stated | Yes for an internal comparison and published numbers; the SuperGlue licence forbids giving others access, so no weights or code leave the cluster. Owner to confirm | Google Drive is unlikely to reach through the proxy; Docker may be unavailable (convert to Apptainer); needs a GPU (authors timed an RTX 3090 with 24 GB) |
| Plain SIFT with RANSAC | OpenCV from the VALIS environment; similarity or affine fit | Apache-2.0 for OpenCV (general knowledge, **unverified** here) | Yes | Fails often on cross-modal pairs; that is the point. The RegWSI paper reports it failed on over 10 percent of ANHIR and HyReCo pairs |
| Vendor alignment as shipped | Read the Loupe JSON, the Explorer CSV or the Space Ranger files; no vendor code runs | Vendor formats are read; vendor code never used | Yes | None; a missing or unreadable file is a result, not an error |
| SpatialData landmark alignment | `pip install spatialdata` 0.9.0 (13 Nov 2026), Python 3.12 or newer, napari-spatialdata for placing points | BSD-3-Clause; none | Yes | Python 3.12 needs its own environment; similarity only, so non-rigid planted warps cannot be recovered and the table says so |
| ACCREDIT | From its repository | MIT; none | Deterministic stage only. Its optional rescue agent calls the Anthropic API, which is not used (no paid API) | Whether the deterministic stage runs without the key is **unverified**; if it cannot, it is dropped and the paper says why. Its quality score is also a secondary metric, so its scores are circular (section 5) |

Excluded as comparators: HEST (non-commercial and its fiducial detector is an AGPL model), SuperGlue as a standalone
matcher, MASt3R, CODA and HistoReg (licence), STARgrid (needs sequencing reads, no H&E and matrices input), NOVIUM (a
viewer and check, no proposer) and vis_palom_reg (CytAssist image only, no licence file). Their rows are in
`docs/LANDSCAPE.md`.

Which comparator runs on which task:

| Task kind | Comparators |
| --- | --- |
| Same-section H&E and Xenium morphology | PHARAOH, VoltRon, palom, histoalign, the plain SimpleITK baseline, VALIS, ITK-elastix, STalign, DeeperHistReg and RegWSI, SIFT with RANSAC, ACCREDIT (deterministic), the vendor file, SpatialData landmarks |
| H&E and a Visium HD reference image | VoltRon, palom, the plain SimpleITK baseline, VALIS, ITK-elastix, SIFT with RANSAC, the vendor file |
| Adjacent-section H&E | VoltRon, palom, the plain SimpleITK baseline, VALIS, ITK-elastix, DeeperHistReg and RegWSI, SIFT with RANSAC |
| Position-only CosMx against an H&E | The plain SimpleITK baseline, STalign (cells as points), ITK-elastix |
| Histology only (harness check) | VALIS, DeeperHistReg and RegWSI, ITK-elastix |

CPU and GPU: every set can be handled on CPU by our tool and by every comparator except DeeperHistReg and RegWSI, which
want a GPU. VALIS, PHARAOH, STalign, ITK-elastix, wsireg, palom, OpenCV and SpatialData are CPU runs per their own pages
(VALIS: "CPU only" in the paper; PHARAOH: no GPU needed; STalign: no GPU required). Whether VALIS 1.2.0 can use a GPU
through its torch dependency is **unverified**. A nucleus segmentation model, if the tool uses one, is the only other
place a GPU helps and is optional.

## 7. Budget, fetch list and disk plan

**Hard limits.** At most 400 GB for all benchmark data, counting kept source files and every intermediate. The cleared
list, `benchmarks/fetch/manifest.tsv`, is 194.5 GB in 196 rows (decimal gigabytes), with no reservations: every size was
measured. The scratch ceiling is 100 GB, so the peak is 294.5 GB and the headroom under the cap is 105.5 GB. The archive
has about 4.9 TB free and must never drop below 3.5 TB: before every file, check that free space minus the file size
minus 100 GB is at least 3.5 TB, and stop if it is not. A cumulative counter stops the plan at 400 GB. Nothing is
fetched without the owner's yes.

| Priority | Meaning | Rows | GB | Peak if only this and the ones above it are fetched (GB) |
| --- | --- | --- | --- | --- |
| 1 | Needed: groups A, B, D, G and the first four files of F | 116 | 131.2 | 231.2 |
| 2 | Important: group C and the other Zenodo 20199229 zips | 27 | 23.2 | 254.4 |
| 3 | Good to have: group E, H, I | 53 | 40.1 | 294.5 |

**How files are fetched.** One file at a time. Whole files for the 10x top-level files (H&E, CSV, `tissue_image.btf`,
`spatial.tar.gz`, `alignment_file.json`) and for the Zenodo files that are small zips. For the members of the large
`outs.zip` bundles, a range read: the zip's central directory is read from the tail of the file, then each wanted member
is read by its header offset and checked against the CRC32 in the directory. Range requests are accepted by the 10x file
server (HTTP 206 with `Content-Range`), by Zenodo (`/api/records/<id>/files/<zip>/content`) and by the NCBI GEO https
server (tested on 10 December 2026 with 4-byte and central-directory reads). The fetch code treats any reply other than
206 as a failure and stops, so a server that ignores ranges can never stream a whole file by accident, and caps the
central-directory read at 24 MB per zip. Whole `outs.zip` bundles for the 21 Xenium sections would be 397.2 GB; the four
members wanted from each are 19.3 GB together, which is what makes the plan fit. Checksums: Zenodo publishes an MD5 per
file (recorded in the manifest and compared); the 10x file server publishes none, so SHA-256 is computed after each
download and recorded; zip members carry the CRC32 from the central directory, labelled as such.

**Kept.** The downloaded source file or member exactly as fetched, a `MANIFEST.tsv` per set under `benchmarks/sets/<set>/`
(relative path, bytes, SHA-256, source URL, licence, date fetched, copied from `benchmarks/fetch/manifest.tsv`), in git;
the transforms, landmark tables, per-section result tables, run logs and overlay pictures (where the dataset's terms
allow a picture; CC BY and CC BY-SA do). Images and matrices never enter git.

**Deleted after use.** Everything derived and large: converted pyramidal OME-TIFF, tile caches, warped images,
comparator working directories. Each set has a scratch folder; the set's run script removes it when its results table
is written, and a set whose run failed is cleaned before the next starts. Scratch peak is one set at a time; the largest
single file is the Visium HD P5 image, 14,170,291,562 bytes, so 100 GB is ample.

**Not fetched, with reasons in `held.tsv`:** ACROBAT (21.79 GB validation archive), ANHIR and HyReCo (739.67 GB). The
ACROBAT and ANHIR scoring needs an account the owner has not offered, so the harness check in section 5 uses published
tables on public files instead. Also not in the budget, listed so nobody adds them by accident: Zenodo 18917100
(28.1 GB), Zenodo 21265453 (26.8 GB), the 10x Visium HD binned outputs (15.9 GB for one colon section) and whole
`outs.zip` bundles.

## 8. The audit task

Question: across many public paired datasets, how far is the alignment the authors shipped from the one measured
here, and for what share of sections does it exceed a stated error?

Frame. Public series on GEO, ArrayExpress, BioStudies and Zenodo that hold both an image and spatial molecular
positions, found by a written search protocol (terms, date, repositories) saved before sampling; excluded sources are
those the owner listed above. How many series fall in the frame is **unverified** and must be counted before the sample
size is fixed. A section enters only if its image is at a resolution that can support the thresholds; the share that
cannot is reported, not dropped silently.

Unit and design. The study is the cluster and the section the unit within it. Sample studies at random, stratified by
platform and tissue, then take every section up to a cap per study so one large series cannot dominate.

Measurement. For each section, run the tool without reading the shipped answer; run G3 landmarks on a random one fifth
of sections to check the tool's own error; then compute the displacement between the shipped transform and the tool's
over the tissue mask, in um. Tier every section. Thresholds as in section 5, fixed in advance.

Sample size for a proportion by the usual normal formula, n = 1.96 squared times p(1 minus p) divided by the margin
squared: with p near 0.5, a margin of 10 points needs 97 studies and 5 points needs 385. With p near 0.2, 10 points
needs 62 and 5 points needs 246. Sections within a study are correlated, so the study count above is the effective
sample; counting sections instead would overstate precision. If no shipped alignment is off by more than the
threshold in n studies, the 95 percent upper bound on the rate is about 3 divided by n (60 studies, 5 percent).

Claim supported by a sample of 60 studies: "in a sample of 60 studies, k showed a shipped alignment off by more than
T um, estimate k/60 with a 95 percent interval", and nothing about studies outside the frame. It supports no claim about
the quality of the molecular data, nor about which of two alignments is true when the tool and the authors disagree
without independent landmarks; those cases go to a person.


## 9. Where things live in the repository

`benchmarks/fetch/manifest.tsv` and `benchmarks/fetch/held.tsv` are the fetch list and the held list.
`benchmarks/sets/<set>/` holds, per set: `README.md` (what it is, source URL, licence, date), `MANIFEST.tsv`, the truth
files (G1 references, G3 landmark tables, G2 specifications and seeds), and the run command.
`benchmarks/comparators/<tool>/` holds the environment recipe, the parameter files and the run command for each
comparator. The results are reported in the paper, which is in preparation. The set folder
names follow the development notes, which are not distributed.

## 10. What this design does not show

- No MERFISH, MERSCOPE or Stereo-seq coverage: no open, ungated set with an H&E was found, and SpatialBench's MERSCOPE
  arm could not be read. The paper must say so.
- CosMx is covered by position-only sets with no image and no answer, so it supports only a tissue-level check.
- The Visium family has only vendor-defined truth; a hand landmark between an image and a spot grid does not exist, and
  the Visium and CytAssist sets with only a hires image are held.
- The 10x landmark files give eight points per section; they are an independent check, not a dense one.
- Adjacent-section pairs have no shared cells, so their truth is tissue-level.
- Planted transforms test the search and the tiers, not section-to-section biology.
- ACROBAT and ANHIR are not run, so there is no comparison on the histology-to-histology benchmarks that the field's
  other tools publish.
- Several licences rest on the SpatialData datasets page and search snippets, not on the 10x pages; they are rechecked
  at fetch.
- The audit supports claims about a frame, not about all public data.

## 11. Unverified

- Licence terms of the 10x dataset files as stated by 10x itself (pages refused automated reads).
- Whether the GEO and 10x copies of the three colorectal alignment CSVs are byte-identical (sizes match; no file is
  downloaded before the owner's yes).
- Which H&E in Zenodo 20199229 `consecutive/` belongs to which section, which H&E goes with which CosMx slide, and
  whether the `xenium/` images are the same sections that were run.
- Whether the Xenium image inside `UnumLocalia.zip` is a DAPI image the tool can read, and the format of its keypoint
  and matrix files beyond their sizes.
- Whether PHARAOH's pancreatic ductal adenocarcinoma dataset is the cleared pancreatic add-on section, and ACCREDIT's
  accession list.
- Whether PHARAOH's licence reading allows the comparison run, and whether ACCREDIT's deterministic stage runs without
  its external model call.
- SpatialBench's registration method, landmarks and accessions (full text unreadable).
- Whether VALIS 1.2.0 can use a GPU.
- The number of public series in the audit frame.
