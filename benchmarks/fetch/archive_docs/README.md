# TissueTie benchmark data

Public data fetched on 10 December 2026 for the TissueTie alignment benchmark (the tool that aligns a tissue image to
spatial molecular data). The list of what was fetched is the manifest `code/manifest.tsv` (196 rows); what was
actually obtained, with sizes, SHA-256 checksums and integrity results, is `MANIFEST_FETCHED.tsv`; `SHA256SUMS`
lists every file (check with `sha256sum -c SHA256SUMS` from this folder).

**This is evaluation data and never training data.** Nothing here may enter a training corpus, a pre-training
registry or a fine-tuning set of any model. It lives beside, and not inside, `LungChat_HE_pretraining` so that no
training registry can pick it up. Do not add files that are not rows of the manifest.

Layout: `sets/<set>/<file>` (whole files, and members read out of remote zip files by HTTP range request, stored
under the member's own file name); `code/` holds the fetcher `fetch.py`, the integrity checker `integrity.py`, the
manifest and the job files that were run; `.state/` holds one small JSON record per manifest row; `LICENCES.md`
gives the licence of each source and how it was checked.

Sources (all anonymous downloads, no account, no login):

| Set | Source | Files | GB |
| --- | --- | --- | --- |
| brain_gbm | https://cf.10xgenomics.com/samples/xenium/2.0.0/Xenium_V1_Human_Brain_GBM_FFPE | 6 | 7.86 |
| breast_5k | https://cf.10xgenomics.com/samples/xenium/3.0.0/Xenium_Prime_Breast_Cancer_FFPE | 6 | 8.15 |
| breast_rep1 | https://cf.10xgenomics.com/samples/xenium/1.0.1/Xenium_FFPE_Human_Breast_Cancer_Rep1 | 6 | 2.09 |
| breast_rep2 | https://cf.10xgenomics.com/samples/xenium/1.0.1/Xenium_FFPE_Human_Breast_Cancer_Rep2 | 6 | 1.85 |
| cervix_5k | https://cf.10xgenomics.com/samples/xenium/3.0.0/Xenium_Prime_Cervical_Cancer_FFPE | 6 | 6.91 |
| crc_io | https://cf.10xgenomics.com/samples/xenium/2.0.0/Xenium_V1_Human_Colorectal_Cancer_Addon_FFPE | 6 | 2.97 |
| heart | https://cf.10xgenomics.com/samples/xenium/1.9.0/Xenium_V1_hHeart_nondiseased_section_FFPE | 6 | 0.82 |
| liver_cancer | https://cf.10xgenomics.com/samples/xenium/1.9.0/Xenium_V1_hLiver_cancer_section_FFPE | 6 | 1.82 |
| mouse_colon | https://cf.10xgenomics.com/samples/xenium/2.0.0/Xenium_V1_mouse_Colon_FF | 6 | 2.37 |
| ovary_5k | https://cf.10xgenomics.com/samples/xenium/3.0.0/Xenium_Prime_Ovarian_Cancer_FFPE | 6 | 4.78 |
| prostate_5k | https://cf.10xgenomics.com/samples/xenium/3.0.0/Xenium_Prime_Human_Prostate_FFPE | 6 | 3.80 |
| skin_melanoma_5k | https://cf.10xgenomics.com/samples/xenium/3.0.0/Xenium_Prime_Human_Skin_FFPE | 6 | 1.95 |
| tonsil_flh | https://cf.10xgenomics.com/samples/xenium/1.9.0/Xenium_V1_hTonsil_follicular_lymphoid_hyperplasia_section_FFPE | 6 | 4.98 |
| tonsil_rfh | https://cf.10xgenomics.com/samples/xenium/1.9.0/Xenium_V1_hTonsil_reactive_follicular_hyperplasia_section_FFPE | 6 | 5.25 |
| crc_P1 | https://cf.10xgenomics.com/samples/xenium/2.0.0/Xenium_V1_Human_Colon_Cancer_P1_CRC_Add_on_FFPE | 6 | 9.29 |
| crc_P2 | https://cf.10xgenomics.com/samples/xenium/2.0.0/Xenium_V1_Human_Colon_Cancer_P2_CRC_Add_on_FFPE | 6 | 7.50 |
| crc_P5 | https://cf.10xgenomics.com/samples/xenium/2.0.0/Xenium_V1_Human_Colon_Cancer_P5_CRC_Add_on_FFPE | 6 | 10.42 |
| hd_Human_Colon_Cancer_P1 | https://cf.10xgenomics.com/samples/spatial-exp/3.0.0/Visium_HD_Human_Colon_Cancer_P1 | 3 | 12.65 |
| hd_Human_Colon_Cancer | https://cf.10xgenomics.com/samples/spatial-exp/3.0.0/Visium_HD_Human_Colon_Cancer | 3 | 11.16 |
| hd_Human_Colon_Cancer_P5 | https://cf.10xgenomics.com/samples/spatial-exp/3.0.0/Visium_HD_Human_Colon_Cancer_P5 | 3 | 14.25 |
| zenodo_20199229 | https://zenodo.org/api/records/20199229 | 7 | 15.39 |
| zenodo_21713660 | https://zenodo.org/api/records/21713660 | 1 | 2.23 |
| kidney_ccrcc | https://cf.10xgenomics.com/samples/xenium/4.0.0/Xenium_V1_Human_Kidney_FFPE_Protein_updated | 6 | 4.47 |
| mouse_femur_formic | https://cf.10xgenomics.com/samples/xenium/1.9.0/Xenium_V1_mFemur_formic_acid_24hrdecal_section | 6 | 3.60 |
| lymph_node_5k | https://cf.10xgenomics.com/samples/xenium/3.0.0/Xenium_Prime_Human_Lymph_Node_Reactive_FFPE | 6 | 3.37 |
| pancreas_cancer | https://cf.10xgenomics.com/samples/xenium/1.6.0/Xenium_V1_hPancreas_Cancer_Add_on_FFPE | 6 | 4.48 |
| hd_Human_Colon_Normal_P3 | https://cf.10xgenomics.com/samples/spatial-exp/3.0.0/Visium_HD_Human_Colon_Normal_P3 | 3 | 10.50 |
| hd_Human_Colon_Normal_P5 | https://cf.10xgenomics.com/samples/spatial-exp/3.0.0/Visium_HD_Human_Colon_Normal_P5 | 3 | 13.82 |
| hd_Mouse_Embryo | https://cf.10xgenomics.com/samples/spatial-exp/3.0.0/Visium_HD_Mouse_Embryo | 2 | 2.16 |
| hd_Mouse_Small_Intestine | https://cf.10xgenomics.com/samples/spatial-exp/3.0.0/Visium_HD_Mouse_Small_Intestine | 2 | 1.67 |
| hd_Mouse_Kidney | https://cf.10xgenomics.com/samples/spatial-exp/3.0.0/Visium_HD_Mouse_Kidney | 2 | 2.62 |
| zenodo_17508360 | https://zenodo.org/api/records/17508360 | 1 | 1.07 |
| zenodo_17508360_ROI_A1 | https://zenodo.org/api/records/17508360 | 4 | 0.28 |
| zenodo_17508360_ROI_A2 | https://zenodo.org/api/records/17508360 | 4 | 0.21 |
| zenodo_17508360_ROI_B1 | https://zenodo.org/api/records/17508360 | 4 | 0.43 |
| zenodo_17508360_ROI_C1 | https://zenodo.org/api/records/17508360 | 4 | 0.26 |
| zenodo_20199229_cosmx_S1 | https://zenodo.org/api/records/20199229 | 3 | 0.11 |
| zenodo_20199229_cosmx_S2 | https://zenodo.org/api/records/20199229 | 3 | 0.11 |
| zenodo_15548055 | https://zenodo.org/api/records/15548055 | 6 | 5.88 |
| zenodo_15550908_11 | https://zenodo.org/api/records/15550908 | 2 | 0.29 |
| zenodo_15550908_12 | https://zenodo.org/api/records/15550908 | 2 | 0.32 |
| zenodo_15550908_21 | https://zenodo.org/api/records/15550908 | 2 | 0.11 |
| zenodo_15550908_22 | https://zenodo.org/api/records/15550908 | 2 | 0.09 |
| zenodo_15550908_23 | https://zenodo.org/api/records/15550908 | 2 | 0.08 |
| zenodo_15550908_24 | https://zenodo.org/api/records/15550908 | 2 | 0.10 |

The 10x Genomics files come from the 10x file server `cf.10xgenomics.com`; the Zenodo files come from the public
records at `zenodo.org`. The scientific question, the ground truth of each set and what it is used for are in the
TissueTie repository, `benchmarks/DESIGN.md`. A dataset's own terms decide whether a figure made from it may be
published.
