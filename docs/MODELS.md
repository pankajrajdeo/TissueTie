# Models: licences, decisions and the default configuration

Written 10 December 2026 by the components agent. The numbers come from the component evaluation; its code is in
`benchmarks/components/`. Rule used: a model is a candidate for the package only if its code,
its weights and the stated terms of its training data are permissive (MIT, BSD, Apache-2.0, CC-BY, CC0) and it is not
gated, and it is recommended only if it shows a measured gain on the real sections over the classical step it would
replace. A component that is merely comparable is reported and left out.

## 1. Licences

Read on 10 December 2026 from the primary sources named in the last column (repository LICENSE or README, Hugging Face model card, paper, dataset page). "Not stated" means the project's own pages say nothing about it; it is not a finding that the terms are open. Eligible for the package only if code, weights and the stated terms of the weights' training data are all permissive (MIT, BSD, Apache-2.0, CC-BY, CC0) and the weights are not gated. A component whose licence allows research evaluation but fails that rule is run as a comparison only and labelled "comparison only, not shippable".

| Component | Code | Weights | Weights' training data | Gated | Eligible | Sources |
| --- | --- | --- | --- | --- | --- | --- |
| StarDist `2D_versatile_he` | BSD-3-Clause | no separate licence stated | MoNuSeg 2018 (grand-challenge page: CC BY-NC-SA 4.0; a Zenodo copy: CC BY 4.0) and the Naylor TNBC set (CC BY 4.0) | no | comparison only (training-data terms conflict) | github.com/stardist/stardist (LICENSE.txt, README); zenodo.org/records/2579118; zenodo.org/records/1473148 |
| Cellpose `nuclei`, `cyto3`, `cpsam` | BSD-3-Clause | README: all Cellpose models are trained on data licensed CC-BY-NC | CC-BY-NC (README) | no | comparison only | github.com/MouseLand/cellpose (LICENSE, README); huggingface.co/mouseland/cellpose-sam |
| InstanSeg `brightfield_nuclei`, `fluorescence_nuclei_and_cells` | Apache-2.0 | `model-index.json` lists Apache-2.0 | paper names CoNSeP, TNBC 2018, MoNuSeg, LyNSeC, NuInsSeg, IHC TMA; their terms were not all checked (MoNuSeg conflict as above) | no | not established: code and weights Apache-2.0, training-data terms unverified | github.com/instanseg/instanseg (LICENSE, model-index.json); arxiv.org/abs/2408.15954 |
| HoVer-Net | MIT | README: PanNuke-derived weights share PanNuke's CC BY-NC-SA 4.0 | PanNuke CC BY-NC-SA 4.0 | no | comparison only | github.com/vqdang/hover_net; warwick.ac.uk/fac/cross_fac/tia/data/pannuke |
| HoVer-NeXt | GPL-3.0 | no licence stated (Zenodo) | PanNuke, Lizard-Mitosis (no terms stated) | no | comparison only (copyleft code) | github.com/digitalpathologybern/hover_next_inference |
| CellViT, CellViT++ | Apache-2.0 with Commons Clause (CellViT++ in part) | none stated; some CellViT++ checkpoints withheld | PanNuke (CC BY-NC-SA 4.0) | no | comparison only, not run here | github.com/TIO-IKIM/CellViT, CellViT-plus-plus |
| SAM, SAM 2 (prompted segmenters) | Apache-2.0 | Apache-2.0 | SA-1B / SA-V terms not read | no | not an H&E nucleus model; not evaluated | github.com/facebookresearch/segment-anything, sam2 |
| CellSAM, micro-sam, DeepCell/Mesmer | Apache-2.0 / MIT / Apache-2.0 | no weights licence found | not found | not found | unknown; not evaluated | repositories named |
| LightGlue (with ALIKED, DISK, SIFT features) | Apache-2.0 | README: weights released under Apache-2.0 | Oxford-Paris distractors, MegaDepth (no terms stated by the project) | no | training-data terms not stated | github.com/cvg/LightGlue, glue-factory |
| SuperPoint, SuperGlue | Magic Leap academic / non-profit non-commercial research licence | same | not found | no | comparison only | github.com/magicleap/SuperPointPretrainedNetwork, SuperGluePretrainedNetwork (LICENSE) |
| DISK | Apache-2.0 | no weights licence stated | not found | no | training-data terms not stated | github.com/cvlab-epfl/disk |
| ALIKED | BSD-3-Clause | no weights licence stated | not stated | no | training-data terms not stated | github.com/Shiaoming/ALIKED |
| LoFTR (kornia re-implementation) | Apache-2.0 | no weights licence stated | ScanNet, MegaDepth (no terms stated) | no | training-data terms not stated | github.com/zju3dv/LoFTR; kornia docs |
| RoMa | MIT (DINOv2 inside: Apache-2.0) | no weights licence stated | MegaDepth, ScanNet | not found | training-data terms not stated | github.com/Parskatt/RoMa |
| XFeat | Apache-2.0 | no weights licence stated | COCO subset, MegaDepth ("check COCO terms of use") | no | training-data terms not stated | github.com/verlab/accelerated_features |
| DINOv2 | Apache-2.0 | Apache-2.0 | LVD-142M, terms not stated | no | code and weights eligible; training-data terms not stated | github.com/facebookresearch/dinov2; huggingface.co/facebook/dinov2-base |
| DINOv3 | custom DINOv3 License | same | not found | yes | comparison only | github.com/facebookresearch/dinov3 |
| H-optimus-0 | not found | Apache-2.0 on the card | proprietary, 500,000+ slides | yes (form, institutional email) | comparison only (gated, private data); weights were already cached on the cluster | huggingface.co/bioptimus/H-optimus-0 |
| OpenMidnight | not found | Apache-2.0 on the card | TCGA (12k slides) | yes (form) | not run | huggingface.co/SophontAI/OpenMidnight |
| H-optimus-1, UNI, UNI2-h, CONCH, Virchow2, Phikon, Phikon-v2 | not found | CC-BY-NC-ND-4.0 or Owkin non-commercial | proprietary or TCGA/CPTAC/GTEx | yes except Phikon | comparison only, not run | the Hugging Face model cards |
| Virchow, Prov-GigaPath, Hibou | not found | Apache-2.0 tag with extra terms | proprietary | yes | not eligible (gated); not run | the Hugging Face model cards |
| Midnight-12k (kaiko-ai) | not found | MIT | TCGA only, no terms cited | no | candidate for dense features; not run | huggingface.co/kaiko-ai/midnight |
| OpenCV, kornia | Apache-2.0 | n/a | n/a | n/a | libraries | repositories |
| histoalign (murti-abhishek) | MIT | none (classical) | n/a | n/a | code reusable with the notice kept | github.com/murti-abhishek/histoalign (LICENSE read on the cluster) |
| PHARAOH 5.0 | non-profit research use only | none (classical) | n/a | n/a | comparison only, never a dependency | github.com/yaosicong1999/PHARAOH (study of 10 Dec) |

## 2. Decision per component

Deciding numbers are medians over the sections of the component evaluation; "gain" is over the classical baseline.

| Component | Decision | Deciding number |
| --- | --- | --- |
| Otsu on the haematoxylin channel (classical detector) | in the default configuration | mutual p50 2.67 um and p90 5.03 um on 11 sections; excess 0.24; 0.55 s per 1 mm window, no weights |
| StarDist `2D_versatile_he` | comparison only, not shippable (training-data terms conflict); also no gain | matched p50 0.56 um smaller than Otsu on 11 of 11 sections but excess +0.014 and 10 of 11 sections not pending (Otsu 11); 28 s per window |
| Cellpose `nuclei`, `cyto3`, Cellpose-SAM | comparison only (CC-BY-NC training data stated in its README); also no gain | Cellpose-SAM excess 0.252 against 0.240, 10 of 11 not pending; 8.7 s per window, 2.4 GB GPU; `nuclei` worse than Otsu (excess 0.186, 9 sections) |
| InstanSeg `brightfield_nuclei` | not shipped: code and weights Apache-2.0 but training-data terms unverified, and no gain | excess 0.261 against 0.240, 11 of 11 not pending (same as Otsu); 92 s per window |
| Adaptive-peak detector (histoalign style) | rejected | excess 0.113, 8 of 11 not pending; 2.4 detections per Xenium nucleus |
| HoVer-Net, HoVer-NeXt, CellViT | comparison only; HoVer-Net and HoVer-NeXt installed and smoke-tested, not scored | non-permissive licences, not evaluated |
| `sift_coarse` (classical, working size at least 4 um/px) | in the default configuration | 25 um success 1.00 on 88 GSE250346 pairs and all Visium controls; 0 false passes in 45 null pairs; 1.4 s per pair, no weights |
| `sift_current` (the present 2 um/px setting) | change to the coarser size | 17 failures in 152 pairs (all 16 GSE297945 pairs and 1 GSE250346) where `sift_coarse` has none |
| `fft_orient_sift` (FFT orientation then SIFT) | equal to `sift_coarse`, left out | median difference -0.01 um; 0 false passes |
| LightGlue (ALIKED, DISK, SuperPoint, SIFT features) | reported, left out | 25 um success 0.97 to 1.00 on GSE250346 and median error within 0.1 to 0.5 um of `sift_coarse`, better on 5 to 9 of 19 sections; SuperPoint and ALIKED false-pass 8 and 7 of 12 Visium null pairs |
| LoFTR | reported, left out | 10 um success 0.89 against 0.77 on GSE250346 but better on 10 and worse on 9 of 19 sections; 16 GB GPU; false-passes 9 of 12 Visium null pairs |
| RoMa | reported, left out | same accuracy as `sift_coarse` (median difference -0.05 um); false-passes 9 of 33 GSE250346 and 12 of 12 Visium null pairs |
| XFeat | reported, left out | median error 0.5 um worse; false-passes 3 of 12 Visium null pairs |
| SuperGlue | comparison only (licence); no gain | median error 0.18 um worse |
| DINOv2 ViT-B/14, H-optimus-0 patch features | rejected | 25 um success 0.33 and 0.43 on GSE250346 against 1.00; H-optimus-0 is gated |
| Own point-set nucleus matching | rejected | 25 um success 0.57 on GSE250346 against 1.00 |
| Detector-free offset profile (classical refinement) | in the default configuration | from a 25 um displaced start it returns every detector to within 0.1 um of the undisplaced numbers; detector-pair translation does not recover at all |
| Affine and thin-plate warp on matched nuclei | no gain over the supplied frame | change mutual p50 by at most 0.15 um, p90 by at most 0.35 um (`benchmarks/components/run_ladder.py`) |
| histoalign (MIT) | do not call; port the offset-profile idea only | its shipped result is 2.65 um mutual p50 against 2.42 um for the supplied frame; its refinement is worth 0.64 um over its own coarse frame (3.29 um without) |
| PHARAOH 5.0 | comparison only, never a dependency | median 1.7 um from the supplied frame at the centre, 30 um on VUILD102MA; run on 1.7 um/px inputs |

## 3. Recommended default configuration

Runs with no weights, on CPU:

1. Coarse placement: SIFT on log-DAPI against the haematoxylin channel at a working size of at least 4 um/px (about
   1536 px on the long side), RANSAC similarity, eight dihedral orientations tried, 30 inliers and a scale between 0.8
   and 1.25 as the validity bar. About 1.4 s per pair; GPU memory none; resident memory was not measured.
2. Nucleus detection: Otsu on the haematoxylin channel. About 0.55 s per 1 mm window.
3. Refinement: the detector-free offset profile (stain at Xenium nucleus centres over a shift grid), then the existing
   measurement and tier rules on unseen windows. The affine and warp steps change nothing measurable on these sections
   but remain the tool's own non-rigid output.
4. Null check: a pair whose coarse placement has fewer than 30 inliers is refused; classical SIFT had no false pass in 45
   null pairs.

Optional model components in this release: none. No learned model in this evaluation shows a measured gain on the real
sections, and the ones that come closest (LoFTR, RoMa, StarDist, InstanSeg) cost 4 to 16 GB of GPU memory or 28 to 92 s
per window and fail one of the rules above (licence, null false passes, or no change in tier).

## 4. The three plain questions

- Does same-section Xenium reach nucleus level, 3 um p90 on unseen windows, with the best combination? No, on these
  sections. Every detector and every refinement, including the supplied frame, histoalign and PHARAOH, ends at a mutual
  p90 of 4.5 to 5.0 um (4.5 um after removing each 200 um square's median offset) and a mutual median of 2.4 to 2.7 um.
  Refinement does not move it, so the floor is the disagreement between the DAPI nucleus and the haematoxylin blob (or
  the image itself: VUILD102MA has no resolvable nuclei in the window I looked at). What would change this is not
  tested: a different nucleus definition on the Xenium side, or full-resolution DAPI.
- Is a learned model needed, or do classical steps suffice? Classical steps suffice for everything measured here:
  coarse placement, orientation, recovery from a 25 um offset and the tier. Learned detectors improve nucleus
  statistics a little and change no tier; learned matchers do not beat SIFT and false-pass the null.
- Port histoalign's ideas or call histoalign? Neither as a dependency. Its refinement idea is already measured as the
  step that matters (0.64 um of mutual p50 over its coarse frame), and the detector-free offset profile does the same job
  from a 25 um start in this code. Its own number (median over 200 um squares of the median offset, 0.9 to 1.2 um by our
  code) is a different, smaller quantity than the per-nucleus median and p90, so it must not be used as a tier
  threshold. No existing MIT tool tested here does better than what is already in the repository: histoalign matches the
  supplied frame at best.

## 5. Vision-language models and OCR (assessment from reasoning, not from sources, nothing run)

No vision-language model or OCR engine was installed, run or licence-checked, and none is built. Where they could in
principle matter: reading a section or sample identifier or a scale bar from a slide-label or scan image to catch a wrong
pairing before any alignment (OCR, a convenience for the null check that the nucleus tier already provides), and
suggesting an orientation or flagging gross failure (a VLM). Against it: orientation is searched exhaustively and
measured, so a guess adds nothing; a language model's answer is not a measured error and cannot set a tier; its output
is not reproducible across versions; no paid API is allowed, so only a local open-weight model would qualify, and its
weights licence and training data would have to be checked as for every model above. Recommendation: do not add either.
The claims in this paragraph have no citation and no run behind them.

## 6. What could not be run or was not done

HoVer-Net and HoVer-NeXt scoring, CellViT, SAM-family, CellSAM, micro-sam, Mesmer, Midnight-12k, the
UNI, CONCH, Virchow and Phikon families and DINOv3 (licence rows only, not run); cellpose_nuclei on THD0008 and VUHD069;
PHARAOH at full resolution (the full-resolution DAPI is not stored); the study's ranks 2 and 3 (phase-correlation tile
keypoints, per-block mutual-information affine). PHARAOH was run before the owner confirmed that a comparison run is
allowed (development notes, not distributed); no code of it is in this repository.
