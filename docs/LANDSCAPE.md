# Other tools that align a tissue image to spatial molecular data

Every page, repository and paper named here was read on 10 December 2026 (web only, nothing downloaded or installed).
Sections 1, 5 and 12 and the PHARAOH, ACCREDIT, histoalign and VoltRon rows were rewritten the same day after an independent
review.
Repository facts (licence, last push, stars) come from the GitHub API for the repository named; package facts come
from the package index's JSON page. Where a fact could not be read it is marked **unverified**. Licence statements are
what the source says, not legal advice. A licence flag means the item cannot be a dependency of this repository
(rule: permissive code and weights only), not that it cannot be run in a separate environment for a comparison.

## 1. Short answer

Every part of the target exists somewhere; the combination does not, as far as a search on 10 December 2026 shows.
Automatic proposals for Xenium: PHARAOH, histoalign, ACCREDIT, VALIS. Automatic Visium HD placement from counts:
STARgrid and Space Ranger 4.0. An error in micrometres without hand landmarks: PHARAOH's benchmark (landmarks),
histoalign (nucleus offset). A per-run accept decision: ACCREDIT (reference-free score), PHARAOH (Stage-2 gates and a
manual queue). Browser landmark review: VoltRon's Shiny app. A stored affine plus non-rigid transform: PHARAOH,
VALIS, DeeperHistReg, wsireg. What no tool found does: report for each section, on Visium, Visium HD and Xenium alike,
an error in micrometres measured on landmarks or nuclei withheld from the fit, use it to accept the section or send
it to a person, and store the accepted affine or non-rigid transform in one portable record, with the accept decision
checked against known error.

The claim this repository may make (wording fixed after an independent review):

> To our knowledge, no open tool reports, for each section and for Visium, Visium HD and Xenium alike, a registration
> error in micrometres measured on landmarks or nuclei withheld from the fit, uses that error to accept the section or
> send it to a person, and stores the accepted affine or non-rigid transform in one portable record. Automatic
> proposals (PHARAOH, histoalign, ACCREDIT, VALIS), a reference-free quality score (ACCREDIT), a nucleus-offset check
> (histoalign), landmark-based review (VoltRon, SpatialData, Loupe, Xenium Explorer) and vendor refinement (Space
> Ranger) each cover part of this. Search date 10 December 2026; Stereo-seq and MERFISH were not covered.

"Browser-based" is a feature, not part of the claim: VoltRon's Shiny app is a browser landmark tool.
Best open building blocks for this repository: ITK-elastix, OpenCV, VALIS (as a component), SpatialData (as the
transform store and readers), LightGlue with DISK or ALIKED, and a nucleus-centroid matching step modelled on the
published Xenium-Align, PHARAOH and histoalign recipes.

## 2. What was unverified in the first pass and what the second pass found

| Item | Finding | Source |
| --- | --- | --- |
| VALIS needs a JVM | Yes. Bio-Formats is Java and VALIS reaches it through jpype; it needs a JDK, `JAVA_HOME` and Maven. It also needs libvips 8.11 or newer. The package index lists `torch>=2.7.1`, `kornia`, `simpleitk`, a pinned `opencv-contrib-python-headless==4.9.0.80` and `numpy<2`. The docs say Python 3.9 or 3.10; the package index says `>=3.9`. | https://valis.readthedocs.io/en/latest/installation.html ; https://pypi.org/pypi/valis-wsi/json |
| VALIS exports a portable transform | Not as a standalone file in what the docs describe. It saves a pickled registrar, a summary spreadsheet, warped OME-TIFF images, and warped QuPath GeoJSON. Warped points are obtained in Python through the slide object. The inverse rigid matrix and the backward displacement fields are reachable as arrays. A portable matrix or field file would have to be written by TissueTie. | https://valis.readthedocs.io/en/latest/examples.html |
| spatialdata-io reads the Loupe alignment JSON | No. For Visium HD the reader takes the CytAssist to microscope transform matrices from the metadata in `feature_slice.h5`, plus `scalefactors_json.json`. The words "Loupe" and "alignment" do not appear as inputs in the reader. A Loupe alignment JSON must be read by this tool itself. | https://raw.githubusercontent.com/scverse/spatialdata-io/main/src/spatialdata_io/readers/visium_hd.py |
| TIAToolbox registration module | Exists: `tiatoolbox.tools.registration.wsi_registration` has a deep feature based registration class (DFBR), a multi-resolution B-spline estimate through SimpleITK (`estimate_bspline_transform`), and `AffineWSITransformer`. Code is BSD-3-Clause; the README says model weights depend on the datasets they were trained on and gives no weights licence. | https://tia-toolbox.readthedocs.io/en/latest/_autosummary/tiatoolbox.tools.registration.wsi_registration.html ; https://raw.githubusercontent.com/TissueImageAnalytics/tiatoolbox/develop/README.md |
| ELD licence | `LICENSE.md` read on 10 December 2026: Creative Commons Attribution-NonCommercial 4.0, under a Samsung R&D copyright header. Non-commercial, so not a dependency. | https://raw.githubusercontent.com/ekvall93/ELD/main/LICENSE.md |
| VoltRon licence | MIT (DESCRIPTION field "MIT + file LICENSE"; LICENSE file names the holder and the year 2025). It needs OpenCV 4.8 or newer as a system library. | https://raw.githubusercontent.com/BIMSBbioinfo/VoltRon/main/DESCRIPTION ; https://raw.githubusercontent.com/BIMSBbioinfo/VoltRon/main/LICENSE |
| Xenium-Align licence | The repository named in the paper could not be found: the GitHub API, the repository page and the raw README all returned 404, and a search found no repository. Licence **unverified**, and code availability itself is now unconfirmed. | https://pmc.ncbi.nlm.nih.gov/articles/PMC12248767/ |
| HEST alignment method | Two parts. Visium: `autoalign_visium` detects slide fiducials with an Ultralytics YOLOv8 model (weights file `visium_yolov8_v1.pt` expected locally, no download source in the code), then fits an affine from fiducials to the slide template. Xenium: `register_dapi_he` runs VALIS (a VALIS fork, with a JVM) on DAPI and H&E with H&E colour deconvolution, optional non-rigid micro-registration. Ultralytics states that its YOLO models fall under AGPL-3.0 by default. | https://raw.githubusercontent.com/mahmoodlab/HEST/main/src/hest/autoalign.py ; https://raw.githubusercontent.com/mahmoodlab/HEST/main/src/hest/registration.py ; https://ultralytics.com/license |
| LoFTR weights licence | Code is Apache-2.0. The four pretrained models are linked with no licence or terms stated. Weights licence **unverified**. The optimal transport variant uses code from SuperGlue that the authors do not redistribute because of its licence. | https://raw.githubusercontent.com/zju3dv/LoFTR/master/README.md |
| RoMa weights licence | Code is MIT (DINOv2 Apache-2.0). The README states nothing about weights, and the latest release has no attached weight files. Weights licence **unverified**. | https://raw.githubusercontent.com/Parskatt/RoMa/main/README.md ; https://api.github.com/repos/Parskatt/RoMa/releases |
| XFeat weights licence | Code is Apache-2.0. Two weight files sit in the repository (`xfeat.pt` 6,247,949 bytes, `xfeat-lighterglue.pt` 10,820,795 bytes) with no separate statement. Training uses MegaDepth and a COCO subset ("check COCO terms of use"). Weights licence **unverified**. | https://raw.githubusercontent.com/verlab/accelerated_features/main/README.md ; https://api.github.com/repos/verlab/accelerated_features/contents/weights |
| DeeperHistReg licence, a conflict | The README says CC-BY-SA; GitHub's API says CC-BY-SA-4.0; the package index lists a GPLv3 classifier with an empty licence field. Three sources, two licences. | https://raw.githubusercontent.com/MWod/DeeperHistReg/main/README.md ; https://pypi.org/pypi/deeperhistreg/json |
| SpatialData Python floor | spatialdata 0.9.0 (13 Nov 2026) needs Python 3.12 or newer. | https://pypi.org/pypi/spatialdata/json |

## 3. Tools that register whole slides or serial sections

Last push is the default branch on 10 December 2026. "Auto" means no human input is needed for a proposal.

| Tool | Registers | Method and mode | Transform output | Licence (code; weights) | Last push, stars | Reported accuracy | Fit | Source |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| VALIS | H&E, IHC, IF, multiplex; warps cell centroids and polygons | BRISK detector with VGG descriptor by default, serial rigid, then non-rigid, optional micro-registration; auto; CPU only per the paper | Warped OME-TIFF, pickled registrar, GeoJSON; no standalone matrix file | MIT; no weights in the default path (optional SuperPoint, SuperGlue, LightGlue paths inherit their licences) | 2025-06-25, 252 stars | ANHIR median of median rTRE 0.00172 (8th of 44 on 20 Feb 2023); ACROBAT 2022 90th percentile error 131.96 um validation and 123.3 um test; 3D liver mean TRE 52.98 um against a 27.3 um baseline, prostate 11.41 um against 15.6 um; tends to overestimate its own error; fails on distant sections, severe deformation, poor staining; tested on brightfield and immunofluorescence only | Component (best base for adjacent sections), run in its own environment because of the JVM and pinned numpy | https://github.com/MathOnco/valis ; https://pubmed.ncbi.nlm.nih.gov/37495577/ ; https://www.ebi.ac.uk/europepmc/webservices/rest/PMC10372014/fullTextXML |
| wsireg | Multimodal WSI graph registration | elastix through ITK-elastix; linear and non-linear; auto | Saved transforms, GeoJSON points and polygons, OME-TIFF or OME-Zarr | MIT; none | 2024-07-04 (package 0.3.10, 4 Jul 2024), 106 stars | None stated | Component or pattern; quiet since mid 2024 | https://github.com/NHPatterson/wsireg ; https://pypi.org/pypi/wsireg/json |
| DeeperHistReg and RegWSI | Multi-stain WSI up to about 220k pixels; RegWSI won ACROBAT 2023 | SuperPoint with SuperGlue affine, then instance-optimisation non-rigid; auto; GPU | Displacement field `.mha`, TIFF | CC-BY-SA (see conflict above). Optional SuperPoint and SuperGlue are "non-commercial, research use only". Weights on a Google Drive folder with no licence stated | 2024-04-26, 112 stars | RegWSI: ACROBAT 100 hidden validation pairs average-median TRE 331.01 um (next best 385.58); ANHIR 251 pairs median-median rTRE 0.0017 (best competitor 0.0015); HyReCo median TRE restained 0.59 um deformable and 12.24 um affine, consecutive 4.96 um deformable and 174.90 um affine; SIFT with RANSAC failed on over 10 percent of ANHIR and HyReCo pairs; failures concentrate on multi-section pairs; the paper has internal inconsistencies (331 vs 137 um; 0.90 vs 0.59 um) | Comparator only; not a dependency | https://github.com/MWod/DeeperHistReg ; https://arxiv.org/html/2404.13108v2 |
| HistoReg | Sequential histology slices | Affine plus deformable (C3D, Greedy) | Unverified | **Unclear**: NOASSERTION; the licence file lists a lab licence plus C3D under GPL-3 | 2022-03-24, 31 stars | Not retrieved | Not usable | https://github.com/CBICA/HistoReg |
| HISAlign | H&E to IHC WSI | Rigid, then optical flow non-rigid | Unverified | MIT | Package 0.2.1, 31 Jul 2026 | None retrieved | Watch; maturity unverified | https://pypi.org/pypi/hisalign/json |
| ASHLAR | Tiles and cycles of one section | Phase correlation | OME-TIFF | MIT | 2026-08-07, 185 stars | Not applicable to H&E to molecular | Not a fit | https://github.com/labsyspharm/ashlar |
| palom | Layers of mosaics, includes H&E with multiplex | Piecewise alignment: coarse affine (ORB and RANSAC) then block-wise shifts; affine output | OME-TIFF | MIT | 2026-10-17, 68 stars | Mean quality score 0.16 over 14 Xenium samples in ACCREDIT's benchmark (ACCREDIT's own metric, run by the ACCREDIT authors); no landmark accuracy | Component candidate for large images; comparator (ACCREDIT used it as its affine baseline) | https://github.com/labsyspharm/palom ; https://github.com/LeeZhou-bearway/ACCREDIT |
| ITK-elastix, elastix | Any 2D or 3D pair | Mutual information, B-spline; auto; CPU | elastix parameter maps | Apache-2.0 | 2026-11-20 and 2026-12-10; 293 and 592 stars | Library | Adopt as library | https://github.com/InsightSoftwareConsortium/ITKElastix ; https://github.com/SuperElastix/elastix |
| SimpleITK | Generic framework | Many | ITK transform files | Apache-2.0 | 2026-12-10, 1104 stars | Library | Adopt as library | https://github.com/SimpleITK/SimpleITK |
| ANTs | Generic, mostly neuro | SyN diffeomorphic | ITK transforms | Apache-2.0 | 2026-12-10, 1515 stars | Library | Possible; little histology precedent | https://github.com/ANTsX/ANTs |
| TIAToolbox registration | WSI pairs | Deep feature matching, then affine and B-spline through SimpleITK | NumPy matrices, B-spline | BSD-3-Clause code; weights terms unstated | 2026-12-10, 573 stars | Not retrieved | Pattern; weights unverified | https://github.com/TissueImageAnalytics/tiatoolbox |
| bUnwarpJ in Fiji | Elastic pair registration | B-spline; semi | Fiji files | Unverified | not applicable | Used in the vendor's Fiji guide for H&E to Xenium DAPI | Pattern only | https://www.10xgenomics.com/analysis-guides/he-to-xenium-dapi-image-registration-with-fiji |
| Warpy (QuPath extension and Fiji workflow) | Whole slides at cellular precision | elastix automatic, BigWarp semi-automatic correction | RealTransform JSON | Apache-2.0 | 2026-03-12, 35 stars | Paper claims cellular precision; numbers not retrieved | Pattern only (desktop, Java) | https://github.com/BIOP/qupath-extension-warpy ; https://imagej.net/plugins/bdv/warpy/warpy |
| BigWarp | Manual landmark deformable registration | Thin-plate spline on pairs | Landmark CSV | **GPL-2.0** | 2026-10-30, 37 stars | Not applicable | Pattern only | https://github.com/saalfeldlab/bigwarp |
| QuPath | Viewer and annotation host | Not applicable | Not applicable | **GPL-3.0** | 2026-12-09, 1490 stars | Not applicable | Pattern only | https://github.com/qupath/qupath |
| CODA | Serial H&E 3D reconstruction | Elastic registration scripts | Scripts | **No licence** (API null) | 2024-05-07 | Not retrieved | Not usable | https://github.com/ashleylk/CODA |

## 4. Tools specific to spatial omics

| Tool | Registers | Method and mode | Transform output | Licence | Last push | Reported accuracy | Fit | Source |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| SpatialData with napari-spatialdata | Any element: Xenium, Visium, H&E | Landmarks in napari; `align_elements_using_landmarks`; manual | Similarity transform stored as per-element metadata in the SpatialData Zarr store, images not resampled; the tutorial says the chaining API will change | BSD-3-Clause | spatialdata 2026-12-10 (356 open issues); napari-spatialdata 2026-12-01 | None given | Adopt as library for readers and the store; pattern for landmark review | https://github.com/scverse/spatialdata ; https://spatialdata.scverse.org/en/latest/tutorials/notebooks/notebooks/examples/alignment_using_landmarks.html |
| spatialdata-io | Readers for Xenium, Visium, Visium HD | Not applicable | Reads Visium HD matrices from `feature_slice.h5`; does not read Loupe JSON | BSD-3-Clause | 2026-12-10 | Not applicable | Adopt as library | https://github.com/scverse/spatialdata-io |
| sopa | Segmentation pipeline across imaging platforms | Not a registration tool in what was read | SpatialData | BSD-3-Clause | 2026-12-08 | Not applicable | Useful for cells | https://github.com/gustaveroussy/sopa |
| STalign | ST to ST, ST to histology, ST to atlas | Diffeomorphic metric mapping; auto given initialisation; CPU is enough | Python functions; on-disk format not documented | **GPL-3.0** (API; the README states none) | 2026-10-16, 119 stars | Synthetic benchmark on the README, no real-data error | Comparator only | https://github.com/JEFworks-Lab/STalign |
| STIM | Section alignment (SIFT, BigDataViewer) | Java; semi | N5 and XML | **GPL-3.0** | 2025-05-27 | Not retrieved | Pattern only | https://github.com/PreibischLab/STIM |
| PASTE, PASTE2 | Adjacent ST sections by expression and coordinates | Optimal transport | Coordinate mapping | BSD-3-Clause | 2025-02-26, 2025-03-02 | Not retrieved | Not for images; possible expression check between sections | https://github.com/raphael-group/paste |
| moscot | Optimal transport including spatial alignment | Expression based | Transport plan | BSD-3-Clause | 2026-12-07 | Not applicable | Expression only | https://github.com/theislab/moscot |
| GPSA | Deep Gaussian process section alignment | GP | Warp | MIT | 2022-12-14 | Not retrieved | Unmaintained | https://github.com/andrewcharlesjones/spatial-alignment |
| Eggplant | Landmark transfer to a template | GP regression | Coordinates | MIT (package classifier) | Package 0.2.3, 17 May 2022 | Not retrieved | Unmaintained | https://pypi.org/pypi/spatial-eggplant/json |
| ELD | Landmark detection with thin-plate spline for Visium, H&E, ISS, mass spectrometry imaging (Nature Methods 2024, "Spatial landmark detection and tissue registration with deep learning") | Deep landmark detector; auto | Landmarks and spline | **CC BY-NC 4.0** (LICENSE.md text) | not retrieved | Evaluated with TRE and accumulated TRE plus a consistency error (search-result description of the paper; the page itself was not readable) | Pattern only; non-commercial | https://github.com/ekvall93/ELD ; https://www.nature.com/articles/s41592-024-02199-5 |
| Xenium-Align | H&E to Xenium DAPI keypoints, same section | Cellpose or StarDist nuclei, patch PSNR matching, Delaunay graph check, polygon overlap; outputs an Explorer keypoint CSV | Keypoint CSV | **Unverified; repository not found** | not applicable | Share of correct keypoints, no um error: 10 of 12 frozen kidney samples all correct at the first threshold, 11 of 12 at the stricter; 3 of 3 FFPE samples; quality drops with 20 to 30 percent false keypoints; 1.4 to over 45 hours per run; kidney and one skin sample only | Recipe only | https://pmc.ncbi.nlm.nih.gov/articles/PMC12248767/ |
| VoltRon (R) | H&E, Xenium, Visium; same and adjacent sections | OpenCV automatic; manual landmarks in a Shiny app, which runs in a browser | 3x3 affine matrix | MIT | package 0.4.0 | No accuracy in the VoltRon paper retrieved. Both competing preprints benchmark it: PHARAOH's repository reports median TRE 1.64 um for its best of 5 VoltRon configurations on Xenium CRC P1 (0.51 um PHARAOH); ACCREDIT reports mean quality score 0.25 over 15 samples. The OSTA chapter warns automation fails with very different orientation, scale and intensity (Xenium against Visium) | Comparator (R environment); the Shiny app is the existing browser precedent for landmark review | https://raw.githubusercontent.com/BIMSBbioinfo/VoltRon/main/DESCRIPTION ; https://bioconductor.org/books/release/OSTA/pages/crs-spatial-registration.html |
| histoalign | Same-section H&E to Xenium DAPI; Xenium tissue microarrays | Hematoxylin deconvolution against log-scaled DAPI at about 4 um per pixel; SIFT with RANSAC, tries the mirrored H&E; per-region affine by Mattes mutual information (SimpleITK), kept only if mutual information and correlation improve; one affine refitted through accepted regions; auto; CPU | Xenium Explorer `_imagealignment.csv`, per-region transforms JSON, every cell centroid in H&E pixels, per-region QC tables | MIT (LICENSE read) | Created 2026-10-30, last push 2026-12-02, 0 stars, alpha 0.1.0.dev0 | Own nucleus check (Xenium nucleus centroids matched to H&E hematoxylin nuclei within 3 um, median offset per 200 um square, chance control): median of section medians 0.26 um on 33 public 10x Xenium sections against 0.63 um for 10x's shipped alignment; on 14 sections shared with PHARAOH, 0.25 um against PHARAOH 0.36 um (PHARAOH's published transforms, not re-run). The yardstick is histoalign's own, not landmarks; it does not use the registration objective | Closest to automatic proposal plus a micrometre error without hand landmarks, for Xenium only; no Visium or Visium HD; no browser review; comparator and source of a public section list | https://github.com/murti-abhishek/histoalign ; its `benchmarks/README.md` and `benchmarks/datasets.csv` |
| spacemake `align_he_spot_img` | H&E to spot data | Image to spot-count alignment | Unverified | **GPL-2.0** (LICENSE file) | 2026-10-30 | None retrieved | Pattern only | https://spacemake.readthedocs.io/en/dev/tutorials/he_integration.html |
| HEST library | Dataset library with helpers | Visium: YOLOv8 fiducial detection plus affine to the slide template. Xenium: VALIS | JSON of spot positions; VALIS pickle | **CC BY-NC-SA 4.0** for code, data and benchmark; YOLOv8 is AGPL-3.0 by default | 2026-04-16 | Not retrieved | Not usable (also excluded by the owner) | https://github.com/mahmoodlab/HEST |
| affinder | Two images, manual point pairs | Affine, similarity or Euclidean | Matrix | BSD-3-Clause | 2025-08-06 | Not applicable | Pattern for landmark to affine | https://github.com/jni/affinder |
| CosMx napari workflow | H&E to CosMx | affinder then micro-nudging; manual | Affine | Repository licence NOASSERTION | 2026-12-04 | Not applicable | Pattern only | https://nanostring-biostats.github.io/CosMx-Analysis-Scratch-Space/posts/napari-alignment-tools/index.html |
| SPACEc, Squidpy | Analysis toolkits | No image to image registration found | Not applicable | SPACEc unverified; Squidpy BSD-3-Clause | 2026-12-08, 2026-12-10 | Not applicable | Not relevant | https://github.com/scverse/squidpy |

## 5. Newer work found in the second pass (2025 and 2026)

All are preprints or very recent papers. None is a complete tool. Quoted numbers use the units the source uses.

| Work | What it does | What it lacks against our target | Licence and code | Source |
| --- | --- | --- | --- | --- |
| PHARAOH 5.0 (Research Square preprint, 19 June 2026, version 1; repository code is a later version) | Registers a spatial-omics DAPI or DNA image to H&E (and H&E to H&E, DAPI to DAPI) on whole slides, CPU only, about a minute on a laptop. Repository README: mirrored images are detected automatically and no initial alignment is needed; Stage 2 tries ORB then SIFT over reflections and scales with quality gates; Stages 3 and 4 segment nuclei in 100 to 200 tiles and match nuclei and density anchors; Stage 5 fits an affine or homography chosen by cross-validation over tiles; Stages 7 and 8 refit on dense nucleus pairs and keep the refit only if held-out errors improve. A manual alignment window opens only when Stage 2 fails (single run) or a pair is queued in `manual_alignment_queue.json` (batch). Outputs a level-0 homography JSON and CSV; adjacent-section, CODEX and CyCIF runs add a smooth local correction field. Tested on Xenium (many tissues), CosMx kidney (483 fields of view), Orion, CODEX, CyCIF and Visium HD H&E against Xenium H&E on adjacent sections. Preprint version 1 described a user-guided initialisation, errors in pixels (median restoration error 3.29 px against 115.64 px for VALIS on synthetic distortion of an Orion image) and only VALIS as comparator; the repository's benchmark (25 datasets) reports target registration error in micrometres at landmarks annotated by 10x Genomics, with VoltRon (5 configurations), RegWSI = DeeperHistReg 1.0.1 (15) and VALIS 1.2.0 (9) as comparators, for example median 0.51 um on Xenium CRC P1 against 1.64, 2.08 and 1.74 um for the best configurations; a configuration counts as failed if any landmark is more than 12 um off. Scored on six datasets with landmarks and 19 with a 10x matrix (transcript displacement). | No Visium (spot) or MERFISH. No per-section tier and no final error reported per run; the accept decision is Stage-2 gates and a manual queue. No browser review: a PyQt5 desktop GUI plus a headless command line and a parallel batch runner. Xenium DAPI to H&E is affine or homography only. In preprint version 1 Xenium accuracy rested on indirect measures (nucleus coverage with HoverNet masks, transcript distance to the nearest nucleus), which its authors call not definitive. Linux not tested by the authors; macOS and Windows only. | Penn Software licence (LICENSE read 10 December 2026): use, copy and modify for non-profit research purposes only; modifications for internal research, non-commercial or academic use; no distribution to commercial third parties without Penn's written approval; commercial use through the Penn Center for Innovation. Not permissive: never a dependency, never vendored; may be run unmodified for an academic comparison. Dependencies pinned in the README include PyQt5 5.15.11 (GPL-3 or commercial, general knowledge, not read here). Created 2026-01-16, last push 2026-11-19, 10 stars. Install: conda environment from `install_conda_env.sh`, Python 3.10, no package index release. | https://pmc.ncbi.nlm.nih.gov/articles/PMC13308372/ ; https://github.com/yaosicong1999/PHARAOH ; https://raw.githubusercontent.com/yaosicong1999/PHARAOH/main/LICENSE ; https://raw.githubusercontent.com/yaosicong1999/PHARAOH/main/benchmark/README.md ; https://raw.githubusercontent.com/yaosicong1999/PHARAOH/main/manuscript_results/README.md |
| ACCREDIT (bioRxiv preprint 10.64898/2026.08.08.743602, PMC date 14 August 2026) | Registers DAPI, multi-channel protein or Xenium cell-boundary data to H&E and IHC to H&E; six modalities in the README, two benchmarked systematically (DAPI and cell boundaries to H&E). Computes a reference-free composite quality score from 0 to 1 at 8 um per pixel: 0.30 tissue Dice, 0.30 boundary Dice, 0.15 normalised Hausdorff, 0.10 ORB inlier ratio, 0.15 normalised mutual information, times penalties for under-coverage and for signal on background. Accept at 0.65 or more; below 0.45 an optional rescue agent chooses a retry strategy from a fixed list through the Anthropic API (`ANTHROPIC_API_KEY`; `agent/agent.py`); below 0.25 counts as a silent failure. Mean quality score over 16 public 10x Xenium samples (names in the repository CSV: breast, cervical, lung 5K, ovary, mouse brain, bone marrow, liver, colorectal, kidney, pancreas, skin, heart, human lung, prostate, breast Rep1 and Rep2; accessions only in a supplementary table not read): ACCREDIT 0.77, VALIS 0.67, DeeperHistReg 0.59, SimpleITK 0.35, VoltRon 0.25, palom 0.16, with SimpleITK, VoltRon and palom valid on 14, 15 and 14 samples; VALIS ran in Docker at 2000 px and DeeperHistReg in Docker on GPU. Mean cell Dice 0.78 against 0.72 for the 10x alignment (16 of 16 samples), checked against CellViT masks. | No landmark or nucleus error in micrometres: the score that decides acceptance is also the benchmark metric, so the tool is scored by the quantity it uses, and the authors list it as a proxy that can be misled. No Visium, Visium HD, CosMx or MERFISH benchmark. No browser review, no portable transform record. The rescue agent is optional and conditional, not required; the deterministic stage runs without it. Interactive modality confirmation prompt on a single run. No package metadata (README lists a manual pip install). | MIT (LICENSE read: copyright 2026, OHSU developers); default branch `master`; created 2026-07-06, last push 2026-11-07, 0 stars. Article CC BY 4.0. | https://pmc.ncbi.nlm.nih.gov/articles/PMC13640656/ ; https://github.com/LeeZhou-bearway/ACCREDIT ; https://raw.githubusercontent.com/LeeZhou-bearway/ACCREDIT/master/benchmark/evaluation/qcs_all_6methods_4000px.csv |
| AnchorR (preprint, August 2026) | Pathologists place paired landmarks in QuPath on H&E and CosMx cell-type overlays; affine fit with residuals and visual quality control. On six oral sections with 60 landmarks, one whole-slide transform had a mean landmark error of 121.5 um, per-section fits 14.6 um, nine-anchor fits about 20 um in cross-validation. | Manual landmarks, no automatic proposal. | Code location and licence not stated. | https://pmc.ncbi.nlm.nih.gov/articles/PMC13640557/ |
| CORE (arXiv, 2026) | Cell-level coarse to fine registration: dense matching, nuclei centroid rigid step, Coherent Point Drift non-rigid. Bright-field and immunofluorescence WSIs, not spatial molecular data. | Not a molecular-data tool. | No code link found. | https://arxiv.org/abs/2511.03826 |
| GALA (bioRxiv 2025, journal 2026) | Landmark-free coarse to fine alignment of transcriptomics to histology, combining affine and diffeomorphic deformation. | Code not found. | Not found. | https://www.biorxiv.org/content/10.64898/2025.11.29.691288.full.pdf |
| spAlignDE (bioRxiv 2026) | Diffeomorphic registration of structures from spatial transcriptomics, histology and atlases with mismatch-aware differential expression; benchmarked against 12 cross-sample methods. | Results for H&E to Xenium not read in detail. | Not checked. | https://www.biorxiv.org/content/10.64898/2026.09.05.749632 |
| Systematic benchmark of 15 tissue alignment methods (bioRxiv 2026) | Pairwise, 3D, cross-resolution and atlas tasks on spatial transcriptomics, with simulated known coordinates. Concludes no method is best across settings. | Expression-based; full text and method list not available at read time. | Not checked. | https://pmc.ncbi.nlm.nih.gov/articles/PMC13826488/ |
| Publications as benchmarks (arXiv 2611.11796) | Turns papers into 121 spatial transcriptomics alignment tasks for AI agents, with 16 baseline methods. | Whether histology is involved was not read. | Not checked. | https://arxiv.org/abs/2611.11796 |
| STARgrid (bioRxiv 10.64898/2026.10.09.757882, v1 12 October, v2 15 November 2026) | Visium HD pipeline from reads to count matrices; registers the microscope image to the capture grid by matching nuclei to the count pattern (correlation ratio), then checks and corrects the placement against the counts; against Xenium on the same lung section it "places the nuclei where Xenium does or one capture location away" | Needs sequencing reads, so it cannot be run on an H&E plus matrices set; not H&E against a reference image; no Xenium, Visium or CosMx | MIT (repository `BioDepot/stargrid`, formerly `visium-hd-suite`); article CC BY | https://api.biorxiv.org/details/biorxiv/10.64898/2026.10.09.757882 ; https://github.com/BioDepot/stargrid |
| MAPS (bioRxiv 10.64898/2026.09.01.748536, 4 September 2026) | Modality-agnostic platform: alignment of any modality, 3D integration; 34 datasets, 16 platforms, 6 modalities. The abstract does not mention H&E, Xenium, Visium HD, CosMx or micrometre accuracy | Probably expression and coordinate based; full text not read | Code and licence not stated in what was read | https://sciety.org/articles/activity/10.64898/2026.09.01.748536 |
| SpatialBench (bioRxiv 10.64898/2026.04.29.721531, 1 May 2026) | Matched Visium HD, Xenium and MERSCOPE data from mouse spleen with single-cell references. Very probably the "mouse spleen study" with manual landmarks and STalign against the Visium HD H&E that the benchmark design mentions | Full text and data statement could not be read (bioRxiv returned HTTP 403); whether the MERSCOPE arm has a same-section H&E is **unverified** | Article CC BY; data location not read | https://api.biorxiv.org/details/biorxiv/10.64898/2026.04.29.721531 |
| NOVIUM Spatial Explorer (`vinc395/novium-spatial-explorer`) | Browser viewer (Rust server, deck.gl) for Xenium with registered H&E and morphology stains; includes a registration QC that measures H&E or DAPI alignment against Xenium nuclei; never guesses or warps | A viewer and a check, not a proposer; no correction | MIT; created 2026-10-20, 1 star | https://github.com/vinc395/novium-spatial-explorer |
| vis_palom_reg (`DRPTSB/vis_palom_reg`) | Registers a Visium HD high-resolution microscope image to the CytAssist image with palom (coarse affine plus block-wise refinement); writes a Space Ranger style alignment JSON | Microscope image to CytAssist image only; no accuracy stated in what was read | No licence file; created 2026-09-24, 0 stars | https://github.com/DRPTSB/vis_palom_reg |

## 6. Vendor tools (closed)

| Tool | What it does | Output | Licence | Fit | Source |
| --- | --- | --- | --- | --- | --- |
| Space Ranger and Loupe Browser (Visium, Visium HD) | Automatic fiducial, tissue and microscope to CytAssist alignment; fallback is manual alignment in Loupe (fiducials, tissue, 5 to 8 landmarks, auto-refine) | Alignment JSON for `spaceranger count --loupe-alignment` | Proprietary end user agreement: no redistribution, no source, no reverse engineering | Read its output files only; never embed. No published accuracy for the automatic step; one forum report of a manual alignment that produced misplaced fiducials in the summary | https://www.10xgenomics.com/support/software/space-ranger/latest/analysis/visium-hd-loupe-alignment ; https://www.10xgenomics.com/support/software/xenium-explorer/downloads/eula ; https://www.biostars.org/p/9609697 |
| Xenium Explorer | Manual keypoint alignment of H&E or IF to DAPI; at least 6 to 8 keypoints, often 25 to 30 | `<name>_imagealignment.csv`, a 3x3 affine with last row 0 0 1; keypoints CSV; a reused matrix cannot be adjusted afterwards | Proprietary | Adopt the file formats as interchange; do not embed the tool | https://www.10xgenomics.com/support/software/xenium-explorer/tutorials/xe-image-alignment |
| Space Ranger 4.0 UMI-based registration (4.1 adds DAPI images) | Visium HD and HD 3': refines the microscope image position against the UMI count image by a translation-only cross-correlation search at 2 um per pixel, at most +/-20 um in each direction, no scale or rotation; on by default, off with `--umi-registration`; skipped with `--unknown-slide`; "on rare occasions" converges on an incorrect answer, usually flagged in the web summary; separate from the CytAssist to microscope feature matching that Space Ranger has used since 3.1 | Updated image position in the Space Ranger outputs (`--umi-to-image-offset` to supply one) | Proprietary | The vendor alignment of a Visium HD run made with Space Ranger 4.0 or later already includes this step; no accuracy figure is published beyond the stated bound | https://www.10xgenomics.com/support/software/space-ranger/4.0/algorithms-overview/image-processing |

## 7. Learned matchers

| Matcher | Code licence | Weights licence | Last push | Fit | Source |
| --- | --- | --- | --- | --- | --- |
| LightGlue | Apache-2.0 | Apache-2.0 for its own weights; SuperPoint follows a restrictive licence (weights and inference file); DISK follows Apache-2.0; ALIKED BSD-3-Clause; SIFT and DoGHardNet not stated | 2026-10-25 | Component, DISK or ALIKED variants only | https://raw.githubusercontent.com/cvg/LightGlue/main/README.md |
| SuperPoint with SuperGlue | NOASSERTION | Non-commercial research licence: no sublicensing, no access for third parties, derivatives owned by the licensor | 2024-08-30 | Not usable on a public deployment | https://raw.githubusercontent.com/magicleap/SuperGluePretrainedNetwork/master/LICENSE |
| DISK | Apache-2.0 | Apache-2.0 per the LightGlue README | 2023-12-15 | Component | https://github.com/cvlab-epfl/disk |
| ALIKED | BSD-3-Clause | BSD-3-Clause per the LightGlue README | 2024-05-05 | Component | https://github.com/Shiaoming/ALIKED |
| LoFTR | Apache-2.0 | **Unverified** (none stated) | 2024-05-31 | Possible | https://github.com/zju3dv/LoFTR |
| RoMa | MIT (DINOv2 Apache-2.0) | **Unverified** | 2026-01-23 | Possible dense matcher | https://github.com/Parskatt/RoMa |
| XFeat | Apache-2.0 | **Unverified**; training data MegaDepth and COCO terms | 2025-01-15 | Possible | https://github.com/verlab/accelerated_features |
| OmniGlue | Apache-2.0 | Unverified | 2024-08-12, archived | Not recommended | https://github.com/google-research/omniglue |
| MASt3R | CC BY-NC-SA 4.0 (LICENSE text) | Non-commercial | 2025-06-30 | Not usable | https://raw.githubusercontent.com/naver/mast3r/main/LICENSE |
| XoFTR | Apache-2.0 | Unverified; thermal to visible, not H&E to DAPI | 2025-08-20 | Pattern only | https://github.com/OnderT/XoFTR |
| kornia | Apache-2.0 | Per model | 2026-12-10 | Library; check each model | https://github.com/kornia/kornia |

No source tests any of these matchers on H&E against a DAPI image. Whether they work there is **unverified**. The vendor's
guide says brightfield hematoxylin darkens nuclei while fluorescent DAPI brightens them, so the signals are negatively
correlated and one image has to be inverted or colour-deconvolved first.

## 8. Interface patterns (licences only)

OpenSeadragon BSD-3-Clause; Vitessce MIT; Viv MIT; TissUUmaps MIT (no registration function found in its docs or by
search); HistomicsUI Apache-2.0; napari BSD-3-Clause; Xenium Explorer and Loupe proprietary. Browser precedents for
registration: VoltRon's Shiny app (manual landmarks, affine, MIT) and the NOVIUM viewer (registration QC only, MIT).
No browser tool was found that shows an automatic proposal with a held-out error and lets a person correct it for
spot, bin and cell data. Sources: https://github.com/openseadragon/openseadragon ;
https://github.com/vitessce/vitessce ; https://github.com/hms-dbmi/viv ; https://github.com/TissUUmaps/TissUUmaps ;
https://github.com/DigitalSlideArchive/HistomicsUI ; https://github.com/napari/napari ;
https://tissuumaps.github.io/TissUUmaps-docs/ .

## 9. Ranked recommendation

(a) Same-section H&E to Visium or Visium HD with a reference image and fiducials: ingest the Space Ranger and Loupe
output (scale factors, alignment JSON, `tissue_positions`) through our own reader, because spatialdata-io does not read
the Loupe JSON; measure it; for a user-supplied full-resolution H&E, register it to the low-resolution reference with
ITK-elastix affine or LightGlue with DISK or ALIKED, then review landmarks.

(b) H&E to Xenium DAPI, same section: use Xenium Explorer's matrix and keypoint CSV as the interchange format; propose by
matching nucleus centroids from a hematoxylin channel against DAPI nuclei (the Xenium-Align, PHARAOH and histoalign
recipes, written afresh), refine with ITK-elastix; fall back to feature matching on inverted DAPI (the vendor's Fiji guide).

(c) H&E on an adjacent section: VALIS as the first component, wsireg or ITK-elastix as the alternative. Do not depend on
DeeperHistReg or RegWSI. Be explicit that adjacent sections share no cells, so only a tissue-level residual exists.
Published precision: VALIS 90th percentile 123 to 132 um on ACROBAT; RegWSI deformable median 4.96 um on HyReCo
consecutive sections.

(d) Several sections or tissue microarray cores: nothing handles this well. Split into pieces first, then use (a) to (c)
per piece, with review.

What none does well: a residual independent of the fit reported per run in um and tied to an accept decision that has
been checked against known error; non-rigid transforms stored in a common store across platforms; multi-section slides;
Visium and Visium HD alongside Xenium in one tool.

## 10. Licence flags

Copyleft: STalign GPL-3.0, STIM GPL-3.0, QuPath GPL-3.0, BigWarp GPL-2.0, spacemake GPL-2.0, YOLOv8 AGPL-3.0 by
default. Share-alike: DeeperHistReg. Non-commercial or research only: SuperGlue, SuperPoint, MASt3R, HEST, PHARAOH
(Penn non-profit research licence), ELD (CC BY-NC 4.0). Cellpose weights: the README says all Cellpose models are
trained on CC-BY-NC data while the Hugging Face card says BSD-3-Clause (section 12). Proprietary: Space Ranger, Loupe,
Xenium Explorer. No licence: CODA, vis_palom_reg. Not found or unclear: Xenium-Align (repository not found), HistoReg.

## 11. Still unverified

- Licence of Xenium-Align; the repository is still not found (`YuLin-code/Xenium-Align` returns 404).
- Licences of LoFTR, RoMa and XFeat weights; of the StarDist `2D_versatile_he` weights and the InstanSeg weights.
- Whether any matcher works on H&E against DAPI.
- Whether ACCREDIT's deterministic stage runs end to end without the API key (the README says the agent is optional;
  not run).
- Accuracy in um for ELD (paper page not readable), Warpy, TIAToolbox registration and HistoReg.
- Space Ranger's automatic alignment has no published accuracy except the +/-20 um bound of the UMI refinement.
- GPL status of every PHARAOH dependency other than PyQt5.
- Whether SpatialBench's MERSCOPE arm has a same-section H&E, and the MAPS code and licence (full texts not readable).
- Stereo-seq and MERFISH registration: not surveyed beyond a search; StereoMap and SAW are vendor tools.
- Whether a deployed web tool exists that was not indexed by the searches.

## 12. Segmentation models that registration may call

Read from the repositories and model cards on 10 December 2026; nothing downloaded.

| Component | Code licence | Weights licence as stated | Source |
| --- | --- | --- | --- |
| StarDist | BSD-3-Clause (LICENSE.txt read; Uwe Schmidt, Martin Weigert) | Not stated for any pretrained model. `2D_versatile_he` is described as trained on the MoNuSeg 2018 training data and the TNBC dataset (Naylor et al.); MoNuSeg images come from TCGA and no licence for that data was read. **Unverified** | https://raw.githubusercontent.com/stardist/stardist/main/LICENSE.txt ; https://raw.githubusercontent.com/stardist/stardist/main/README.md |
| Cellpose | BSD-3-Clause (LICENSE text; HHMI). The README badge text still says "Licence: GPL v3", so the repository contradicts itself on its face | README: "All Cellpose models are trained on data that is licensed under CC-BY-NC. The Cellpose annotated dataset is also CC-BY-NC." | https://github.com/MouseLand/cellpose |
| Cellpose-SAM (`cpsam`, and `cpsam_v2` from June 2026) | as Cellpose | Hugging Face model card `mouseland/cellpose-sam` is tagged `bsd-3-clause`; the repository README says all Cellpose models are trained on CC-BY-NC data. The two statements conflict, so treat the weights as not cleared for a permissive-only repository | https://hf.co/mouseland/cellpose-sam |
| InstanSeg | Apache-2.0 (repository licence and LICENSE text) | Not readable without downloading the release zips: the release notes say "Refer to the README in each model folder for licenses and training datasets"; the repository's model index template shows `"license": "Apache-2.0"` as an example only; the README says its authors want more permissively licensed training data. **Unverified** | https://github.com/instanseg/instanseg ; https://api.github.com/repos/instanseg/instanseg/releases |

Consequence: for a permissive-only release, a segmentation model is either trained by this project on permissively
licensed data, or the nucleus step is classical (colour deconvolution, thresholding, as PHARAOH and histoalign do), or
the weights licence is cleared before the model is chosen.

