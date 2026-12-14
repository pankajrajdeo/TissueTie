import json
import sys
from pathlib import Path

import pandas as pd

LM = Path(sys.argv[1] if len(sys.argv) > 1 else "<projects>/LungMAP_Histopathology")
OUT = Path(__file__).with_name("sections.tsv")
W = "<work>/LungChat/pt1/W/datasets"
RUNS = "<work>/LungMAP_Histopathology/runs/molecular_qc"
QC = pd.read_csv(LM / "experiments/molecular_qc/qc_by_section.tsv", sep="\t")
SLIDES = pd.read_csv(LM / "data/registry/slides.tsv", sep="\t", low_memory=False)
TRANSFORMS = LM / "experiments/molecular_qc/transforms"
TRAINING_SPLITS = ("train", "unassigned")
SPATIAL = r"^{pre}spatial/[^/]+$"

CASES = {
    "S-BSST1410": "1 Visium on the same scan as the pyramid",
    "E-MTAB-11640": "1 Visium on the same scan as the pyramid",
    "E-MTAB-11265": "1 Visium on the same scan as the pyramid",
    "Zenodo-14620362": "2 Visium whose positions are in another frame",
    "GSE288479": "3 Visium on a cropped H&E",
    "GSE288758": "4 Visium HD",
    "GSE315411": "5 Xenium with a supplied transform",
    "STHELAR": "5 Xenium with a supplied transform",
    "GSE250346": "6 Xenium on the same section with no supplied transform",
    "GSE297945": "7 Xenium on an adjacent section",
    "GSE288607": "8 Layers whose pyramid is the positions' own image (GSE288607)",
    "GSE312053": "8 Layers with no positions",
}

GSE250346_TAR = {
    "THD0008": "GSM7990532_output-XETG00048__0003392__THD0008__20230313__191400.tar.gz",
    "VUHD069": "GSM7990537_output-XETG00048__0003789__VUHD069__20230308__003731.tar.gz",
    "VUHD095": "GSM7990538_output-XETG00048__0003789__VUHD095__20230308__003731.tar.gz",
    "VUILD102MA": "GSM7990542_output-XETG00048__0003817__VUILD102MA__20230308__003730.tar.gz",
    "VUILD102LA": "GSM7990543_output-XETG00048__0003817__VUILD102LA__20230308__003731.tar.gz",
    "VUILD105MA2": "GSM7990546_output-XETG00048__0003789__VUILD105MA2__20230308__003731.tar.gz",
    "VUILD48LA2": "GSM7990552_output-XETG00048__0003789__VUILD48LA2__20230308__003731.tar.gz",
    "VUILD78MA": "GSM7990554_output-XETG00048__0003400__VUILD78MA__20230313__191400.tar.gz",
    "VUILD78LA": "GSM7990555_output-XETG00048__0003400__VUILD78LA__20230313__191400.tar.gz",
    "VUILD91MA": "GSM7990556_output-XETG00048__0003400__VUILD91MA__20230313__191400.tar.gz",
    "VUILD91LA": "GSM7990557_output-XETG00048__0003400__VUILD91LA__20230313__191400.tar.gz",
}
GSE250346_COMBINED = ("VUILD105MA1", "VUILD48LA1")

GSE315411 = {
    "GSM9427181": dict(slide="Xen0069221_NB_PDLTMA6-11", cells="GSM9427181_output-XETG00048_0069221_NB_PDLTMA06-11_5K_20251010_231325_cells.csv.gz",
                       align="GSM9427181_Xen0069221_NB_PDLTMA6-11_alignment_files.tar.gz", qc="GSM9427181 (5K)"),
    "GSM9427182": dict(slide="Xen0069259_NB_PDLTMA6-10", cells="GSM9427182_output-XETG00048_0069259_NB_PDLTMA06-10_5K_20251010_231325_cells.csv.gz",
                       align="GSM9427182_Xen0069259_NB_PDLTMA6-10_5K_alignment_files.tar.gz", qc="GSM9427182 (5K)"),
    "GSM9427183": dict(slide="Xen0069259_NB_PDLTMA6-10", cells="GSM9427183_output-XETG00048_0069259_NB_PDLTMA6-10-v1_20251006_221746_cells.csv.gz",
                       align="GSM9427183_Xen0069259_NB_PDLTMA6-10_v1_alignment_files.tar.gz", qc="GSM9427183 (v1)"),
    "GSM9427184": dict(slide="Xen0069271_NB_PDLTMA6-9", cells="GSM9427184_output-XETG00048_0069271_NB_PDLTMA6-9_20251006_221746_cells.csv.gz",
                       align="GSM9427184_Xen0069271_NB_PDLTMA6-9_alignment_files.tar.gz", qc="GSM9427184 (v1)"),
    "GSM9427185": dict(slide="Xen0069259_NB_PDLTMA6-10", cells="GSM9427185_NB_PDLTMA06-10_5K_with_v1_segmentation_cells.csv.gz",
                       align="GSM9427182_Xen0069259_NB_PDLTMA6-10_5K_alignment_files.tar.gz", qc="GSM9427185 (5K, segmentation"),
}
GSE312053_IMAGES = {
    "GSM9336951_Control_LLL1": None, "GSM9336952_Control_LLL2": None,
    "GSM9336953_Control_LUL": "GSM9336958_Brightfield_images.1_CT01_LUL3",
    "GSM9336954_Control_RLL1": None, "GSM9336955_Control_RLL2": None, "GSM9336956_Control_RML": None, "GSM9336957_Control_RUL": None,
    "GSM9336944_ARDS_LLL1": "GSM9336966_Brightfield_images.8_ARDS-LLL-1",
    "GSM9336945_ARDS_LLL2": "GSM9336960_Brightfield_images.10_ARDS-LLL-2",
    "GSM9336946_ARDS_LUL": "GSM9336965_Brightfield_images.7_ARDS-LUL",
    "GSM9336947_ARDS_RLL1": "GSM9336963_Brightfield_images.4_ARDS-RLL1",
    "GSM9336948_ARDS_RLL2": "GSM9336964_Brightfield_images.6_ARDS-RLL-2",
    "GSM9336949_ARDS_RML": "GSM9336962_Brightfield_images.3_ARDS-RML",
    "GSM9336950_ARDS_RUL": "GSM9336961_Brightfield_images.2_ARDS-RUL",
}


def qc_row(dataset, key):
    sub = QC[(QC.dataset == dataset) & QC.section.astype(str).str.startswith(key)]
    return sub.iloc[0] if len(sub) else None


def handmade(dataset, section):
    path = TRANSFORMS / dataset / f"{section}.json"
    return json.loads(path.read_text()) if path.is_file() else None


def residual_of(dataset, doc):
    if doc is None:
        return None, ""
    if dataset in ("S-BSST1410", "E-MTAB-11640", "E-MTAB-11265", "GSE288758"):
        return doc["placement_residual_um_median"], "median distance of the placement from the supplied or independent placement, um (placement_residual_um_median)"
    if dataset == "Zenodo-14620362":
        return doc["loupe_vs_registered_um_median"], "median distance between the registered placement and the authors' Loupe placement, um (loupe_vs_registered_um_median)"
    if dataset == "GSE288479":
        return doc["registered_vs_spot_extent_um"], "distance between the registered crop origin and the origin implied by the in-tissue spot extent, um"
    if dataset == "GSE288607":
        return doc.get("density_search_shift_um"), "density-search shift from the supplied frame, um (no second image exists)"
    if dataset == "GSE315411":
        return doc["keypoint_residual_um_median"], "median residual at the authors' keypoints, um"
    if dataset == "STHELAR":
        return doc["density_search_shift_um"], "density-search shift from the supplied frame, um"
    if dataset == "GSE250346":
        return doc["unseen_window_statistics_supplied_frame"]["p90_matched_8um"], "p90 of matched nucleus distances on unseen windows, um (bounded by the 8 um gate)"
    if dataset == "GSE297945":
        return doc["local_shift_field_um"]["median_um"], "median local shift of 1.5 mm windows, um (tissue level only)"
    return None, ""


def slide_um(dataset, slide):
    sub = SLIDES[(SLIDES.dataset_id == dataset) & (SLIDES.slide_id == slide)]
    return float(sub.um_per_px.iloc[0]) if len(sub) and str(sub.um_per_px.iloc[0]).replace(".", "").isdigit() else None


def visium_spatial(archive, pattern, dest="spatial"):
    return {"role": "molecular", "archive": archive, "pattern": pattern, "dest": dest}


def make_row(dataset, section, **kw):
    base = dict(set=dataset, section=section, subject="", split="", platform="", pairing="", case=CASES[dataset],
                extract=[], molecular_arg="", image="", reference_arg="", alignment_arg="", px_um_registry="", px_um_pyramid="",
                px_um_native="", handmade_transform="", handmade_archive="", handmade_tier="", handmade_residual_um="",
                handmade_residual_basis="", expected="aligned", mem_mb=32000, wall="1:30", notes="")
    base.update(kw)
    return base


def build():
    rows = []
    skipped = {}

    def skip(dataset, qc_split):
        skipped.setdefault(dataset, {}).setdefault(qc_split, 0)
        skipped[dataset][qc_split] += 1

    def fill(row, dataset, section, qc_key=None, slide=None, image_name=None):
        doc = handmade(dataset, section)
        q = qc_row(dataset, qc_key or section)
        res, basis = residual_of(dataset, doc)
        row["handmade_transform"] = f"experiments/molecular_qc/transforms/{dataset}/{section}.json" if doc else ""
        row["handmade_archive"] = f"{W}/{dataset}/alignment/{section}.json" if doc else ""
        row["handmade_tier"] = "" if q is None else q.alignment_tier
        row["handmade_residual_um"] = "" if res is None else round(float(res), 4)
        row["handmade_residual_basis"] = basis
        if doc:
            tf = doc["target_frame"]
            row["image"] = tf["pyramid_path"]
            row["px_um_pyramid"] = tf["um_per_px_declared"]
            row["px_um_native"] = tf["native_um_per_px_of_source_image"]
            row["subject"] = doc.get("subject", "")
            row["split"] = doc.get("split", "")
        row["px_um_registry"] = slide_um(dataset, slide or section) or ""
        return row

    for ds in ("S-BSST1410", "E-MTAB-11640", "E-MTAB-11265"):
        for _, q in QC[QC.dataset == ds].sort_values("section").iterrows():
            if q.split not in TRAINING_SPLITS:
                skip(ds, q.split)
                continue
            s = q.section
            if ds == "S-BSST1410":
                ex = [visium_spatial(f"{W}/{ds}/raw/hs_visium_spaceranger_output.zip", SPATIAL.format(pre=f"{s}/")),
                      {"role": "alignment", "archive": f"{W}/{ds}/raw/hs_image_alignment_jsons.zip",
                       "pattern": rf"^image_alignment_jsons/{s}\.json$", "dest": "vendor"}]
                align = f"vendor/{s}.json"
            elif ds == "E-MTAB-11640":
                ex = [visium_spatial(f"{W}/{ds}/raw/{s}_spaceranger_counts.zip", SPATIAL.format(pre=f"{s}/"))]
                align = ""
            else:
                ex = [visium_spatial(f"{W}/{ds}/raw/{s}.tar.gz", r"(^|/)outs/spatial/[^/]+$")]
                align = ""
            row = make_row(ds, s, platform="visium", pairing="same_section", extract=ex, molecular_arg="spatial", alignment_arg=align,
                           )
            rows.append(fill(row, ds, s))
            rows[-1]["notes"] = "reference image: tissue_hires_image.png in the spatial folder, found by the tool"
            if ds == "E-MTAB-11265":
                rows[-1]["wall"] = "2:30"

    for s in ("LC1", "LC2", "LC3", "LC4", "LC5"):
        zp = f"{W}/Zenodo-14620362/raw/TLS_VISIUM_USZ.zip"
        ex = [visium_spatial(zp, rf"^TLS_VISIUM_USZ/10x_Visium/{s}/spatial/[^/]+$"),
              {"role": "alignment", "archive": zp, "pattern": rf"^TLS_VISIUM_USZ/tif_slides/{s}_manual_loupe_alignment\.json$", "dest": "vendor"}]
        row = make_row("Zenodo-14620362", s, platform="visium", pairing="same_section", extract=ex, molecular_arg="spatial",
                       alignment_arg=f"vendor/{s}_manual_loupe_alignment.json")
        row = fill(row, "Zenodo-14620362", s)
        row["notes"] = "supplied positions are 600 to 850 um from the tissue (another frame); pyramid and tiles of LC2 and LC5 declared 0.795, measured 0.780 by the hand-made work; reference image: tissue_hires_image.png in the spatial folder"
        rows.append(row)

    for i, s in ((1, "slide1"), (2, "slide2")):
        tar = f"{W}/GSE288758/raw/GSM87747{'01' if i == 1 else '02'}_{s}.tar.gz"
        ex = [{"role": "molecular", "archive": tar, "pattern": rf"^{s}/{s}_2um_tissue_positions\.parquet\.gz$", "dest": "spatial", "as": "tissue_positions.parquet"},
              {"role": "molecular", "archive": tar, "pattern": rf"^{s}/{s}_2um_scalefactors_json\.json\.gz$", "dest": "spatial", "as": "scalefactors_json.json", "gunzip_if_needed": True},
              {"role": "reference", "archive": tar, "pattern": rf"^{s}/{s}_tissue_hires_image\.png\.gz$", "dest": "spatial", "gunzip": True, "as": "tissue_hires_image.png"}]
        row = make_row("GSE288758", s, platform="visium_hd", pairing="same_section", extract=ex, molecular_arg=f"spatial/{s}_2um_tissue_positions.parquet.gz",
                       reference_arg=f"spatial/{s}_tissue_hires_image.png", mem_mb=48000, wall="2:30")
        row = fill(row, "GSE288758", s, qc_key=f"{s} 2 um bins")
        row["notes"] = "four tissue samples share one slide image; hand-made transform is the 2 um bin frame (200,000 bins sampled); files as shipped by GEO (gzipped, prefixed names); the reference PNG is gunzipped because it ships gzipped; 2 um bin table is 165 MB gzipped"
        rows.append(row)

    s = "SMC19_Visium"
    base = f"{W}/GSE288479/raw/GSM8768597_SMC19_Visium"
    ex = [{"role": "molecular", "archive": base + "_tissue_positions_list.csv.gz", "pattern": "", "dest": "files", "as": "tissue_positions_list.csv"},
          {"role": "reference", "archive": base + "_tissue_hires_image.png.gz", "pattern": "", "dest": "files", "gunzip": True, "as": "tissue_hires_image.png"}]
    row = make_row("GSE288479", s, platform="visium", pairing="same_section", extract=ex,
                   molecular_arg="files/GSM8768597_SMC19_Visium_tissue_positions_list.csv.gz",
                   reference_arg="files/GSM8768597_SMC19_Visium_tissue_hires_image.png")
    row = fill(row, "GSE288479", s)
    row["notes"] = "pyramid is the cropped image; positions are in the uncropped frame; GEO publishes no scalefactors file, so the hires image's scale is unknown (hand-made work derived 0.03269 from a first registration)"
    rows.append(row)

    for _, q in QC[QC.dataset == "GSE288607"].sort_values("section").iterrows():
        if q.split not in TRAINING_SPLITS:
            skip("GSE288607", q.split)
            continue
        s = q.section
        ex = [{"role": "molecular", "archive": f"{W}/GSE288607/raw/{s}_tissue_positions.csv.gz", "pattern": "", "dest": "files", "as": "tissue_positions.csv"},
              {"role": "molecular", "archive": f"{W}/GSE288607/raw/{s}_scalefactors_json.json.gz", "pattern": "", "dest": "files", "as": "scalefactors_json.json", "gunzip_if_needed": True}]
        row = make_row("GSE288607", s, platform="visium", pairing="same_section", extract=ex, molecular_arg=f"files/{s}_tissue_positions.csv.gz",
                       wall="1:00")
        row = fill(row, "GSE288607", s)
        row["notes"] = "the pyramid was built from the full-resolution image the positions are defined on; no second image exists, so no independent registration"
        rows.append(row)

    for g, c in GSE315411.items():
        raw = f"{W}/GSE315411/raw"
        tar = c["cells"].replace("_cells.csv.gz", ".tar.gz") if g != "GSM9427185" else "GSM9427182_output-XETG00048_0069259_NB_PDLTMA06-10_5K_20251010_231325.tar.gz"
        ex = [{"role": "molecular", "archive": f"{raw}/{c['cells']}", "pattern": "", "dest": "outs", "link": True},
              {"role": "molecular", "archive": f"{raw}/{tar}", "pattern": r"(^|/)experiment\.xenium$", "dest": "outs", "count": 1},
              {"role": "alignment", "archive": f"{raw}/{c['align']}", "pattern": r"(^|/)(matrix|keypoints)\.csv$", "dest": "vendor"}]
        row = make_row("GSE315411", g, platform="xenium", pairing="same_section", extract=ex,
                       molecular_arg=f"outs/{c['cells']}", alignment_arg="vendor/matrix.csv", mem_mb=32000, wall="2:00")
        row = fill(row, "GSE315411", g, qc_key=c["qc"], slide=c["slide"])
        row["notes"] = ("the alignment file is the authors' Xenium Explorer matrix of the 5K run of the same slide" if g == "GSM9427185" else
                        "the alignment file is the authors' Xenium Explorer matrix; it is defined on the native 0.2523 um H&E, the pyramid is 0.5 um per pixel; experiment.xenium is taken from the 55 GB output archive, the morphology image is not extracted")
        rows.append(row)

    for s, name in (("sdata_lung_s1", "sdata_lung_s1.zarr.zip"), ("sdata_lung_s3", "sdata_lung_s3.zarr.zip")):
        ex = [{"role": "molecular", "archive": f"{W}/STHELAR/raw/{name}", "pattern": "", "dest": "files", "link": True}]
        row = make_row("STHELAR", s, platform="xenium", pairing="same_section", extract=ex, molecular_arg=f"files/{name}", mem_mb=32000, wall="1:30")
        row = fill(row, "STHELAR", s)
        row["notes"] = "cells and H&E are one SpatialData object (zarr.zip, 15 GB); the H&E-to-global affine is stored inside it; the SpatialData zarr zip is given as shipped"
        rows.append(row)

    for _, q in QC[QC.dataset == "GSE250346"].sort_values("section").iterrows():
        s = q.section
        if q.split != "train":
            skip("GSE250346", q.split)
            continue
        if s in GSE250346_COMBINED:
            src = f"{RUNS}/reg/GSE250346/extract/cells_{s}.csv.gz"
            ex = [{"role": "molecular", "archive": src, "pattern": "", "dest": "outs", "link": True}]
            row = make_row("GSE250346", s, platform="xenium", pairing="same_section", extract=ex, molecular_arg=f"outs/cells_{s}.csv.gz")
            row["notes"] = "combined run: the id-filtered cell table the earlier agent left (docs/ALIGNMENT.md section 6); the combined archive is never opened; no morphology image, no experiment.xenium"
        else:
            tar = f"{W}/GSE250346/raw/xenium_geo/{GSE250346_TAR[s]}"
            ex = [{"role": "molecular", "archive": tar, "pattern": r"(^|/)outs/(cells\.csv\.gz|experiment\.xenium)$", "dest": "outs", "count": 2},
                  {"role": "reference", "archive": tar, "pattern": r"(^|/)outs/morphology_focus\.ome\.tif$", "dest": "outs", "count": 1}]
            row = make_row("GSE250346", s, platform="xenium", pairing="same_section", extract=ex, molecular_arg="outs",
                           reference_arg="outs/morphology_focus.ome.tif", mem_mb=48000, wall="3:00")
            row["notes"] = "per-sample Xenium archive; the H&E is the registered H&E in the Xenium frame (the supplied frame is the identity); the morphology DAPI image is the reference"
        row = fill(row, "GSE250346", s)
        rows.append(row)

    for s, name in (("slide1", "B1_slide1"), ("slide2", "A1_slide2")):
        tar = f"{W}/GSE297945/raw/GSE297945_M-Goliath-{name}_xenium_output.tar.gz"
        ex = [{"role": "molecular", "archive": tar, "pattern": r"(^|/)outs/(cells\.csv\.gz|experiment\.xenium)$", "dest": "outs", "count": 2}]
        row = make_row("GSE297945", s, platform="xenium", pairing="serial_section", extract=ex, molecular_arg="outs",
                       expected="approximate", mem_mb=48000, wall="3:00")
        row = fill(row, "GSE297945", s)
        row["notes"] = "H&E is a serial section adjacent to the Xenium section, so the best possible tier is tissue level; the 20 GB morphology image is not extracted (scratch budget)"
        rows.append(row)

    for s, img in GSE312053_IMAGES.items():
        ex = []
        row = make_row("GSE312053", s, platform="visium_hd", pairing="same_section", extract=ex, molecular_arg=f"{W}/GSE312053/raw/{s}.h5ad",
                       expected="refusal", mem_mb=8000, wall="0:20")
        row["image"] = f"{W}/GSE312053/pyramids/{img}.tif" if img else ""
        row["px_um_pyramid"] = 0.5 if img else ""
        row["px_um_registry"] = 0.219034 if img else ""
        row["handmade_tier"] = "pending"
        row["handmade_residual_basis"] = "no coordinates in the h5ad: nothing can be aligned"
        row["notes"] = ("a Visium HD Flex count matrix with no positions; image paired by lobe name, not verified" if img else
                        "a Visium HD Flex count matrix with no positions; no slide image is registered for this library")
        rows.append(row)

    return rows, skipped


def commands(r):
    mol = r["molecular_arg"] if r["molecular_arg"].startswith("/") else f"$SCRATCH/{r['molecular_arg']}"
    shared = []
    if r["reference_arg"]:
        shared += ["--reference", f"$SCRATCH/{r['reference_arg']}"]
    if r["pairing"] == "serial_section" or r["platform"] in ("visium", "visium_hd"):
        shared += ["--pairing", r["pairing"]]
    image = r["image"] or "<no image registered>"
    align = ["tissuetie", "align", mol, "--image", image, "--out", "$OUT", "--section", r["section"]] + shared
    if r["alignment_arg"]:
        align += ["--alignment", f"$SCRATCH/{r['alignment_arg']}"]
    check = ["tissuetie", "check", "--molecular", mol, "--image", image, "--section", r["section"]] + shared + ["--", "$HANDMADE_SIX"]
    return " ".join(align), " ".join(check)


PILOT = {("S-BSST1410", "V10T03-279-B1"), ("E-MTAB-11640", "WSA_LngSP10972072"), ("Zenodo-14620362", "LC1"), ("GSE288758", "slide1"),
         ("GSE288479", "SMC19_Visium"), ("GSE315411", "GSM9427182"), ("STHELAR", "sdata_lung_s1"), ("GSE250346", "VUHD095"),
         ("GSE297945", "slide1"), ("GSE312053", "GSM9336946_ARDS_LUL"), ("E-MTAB-11265", "6332STDY10289520"), ("GSE288607", "GSM8770961_SARH14")}


def main():
    rows, skipped = build()
    for r in rows:
        r["align_command"], r["check_command"] = commands(r)
        r["expected"] = r["handmade_tier"] if r["expected"] != "refusal" else "refusal"
        r["pilot"] = "yes" if (r["set"], r["section"]) in PILOT else ""
        r["extract"] = json.dumps(r["extract"], separators=(",", ":"))
    cols = ["set", "section", "subject", "split", "platform", "pairing", "case", "molecular_arg", "image", "reference_arg", "alignment_arg",
            "px_um_registry", "px_um_pyramid", "px_um_native", "handmade_transform", "handmade_archive", "handmade_tier",
            "handmade_residual_um", "handmade_residual_basis", "expected", "pilot", "mem_mb", "wall", "align_command", "check_command", "extract", "notes"]
    df = pd.DataFrame(rows)[cols]
    df.to_csv(OUT, sep="\t", index=False)
    print(df.groupby("set").size().to_string())
    print("rows", len(df))
    print("skipped as not training-side", json.dumps(skipped), sum(sum(v.values()) for v in skipped.values()))


if __name__ == "__main__":
    main()
