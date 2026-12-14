import json
from pathlib import Path

VERIFIED = ("nucleus_verified", "tissue_verified")
LAYER_UNITS = ("spot", "spots", "bin", "bins")
PIXEL_NOTE = "Pixel size disagreement: "
ALIASES = {"disagreement": "checks_disagree"}


def _codes(record: dict) -> set:
    found = {r.get("code") for r in record.get("reasons") or [] if isinstance(r, dict)}
    found |= set(record.get("needs_review") or [])
    return {ALIASES.get(c, c) for c in found}


def _passed(block: dict):
    value = block.get("passed_share")
    return value.get("tissue_level") if isinstance(value, dict) else value


def _review(record: dict) -> str:
    project = record.get("project") or "PROJECT"
    return f"Open the review app (tissuetie serve {project}) and look at the proposed placement, or give a starting alignment with --alignment."


def _correct(record: dict) -> str:
    if record.get("project"):
        return (f"Open the review app (tissuetie serve {record['project']}) and correct the placement, or give a starting "
                "alignment with --alignment.")
    return "Run tissuetie align on the same files, which proposes placements and measures each one, or give a better transform."


def _checked_against(record: dict) -> str:
    flagged = [c for c in record.get("cross_checks") or [] if c.get("flag")]
    if not flagged:
        return ""
    c = flagged[0]
    return f" ({c.get('source')} differs from the kept placement by a median of {c.get('median_um')} um, the limit is {c.get('limit_um')} um)"


def next_steps(record: dict) -> list[str]:
    """Plain next-step sentences for a stored section record, a record merged with its measurement and project entry
    (`for_pair`), or the result of `check`. A result that is verified and has nothing to add gets none."""
    tier = record.get("tier") or "pending"
    codes = _codes(record)
    block = record.get("measurement") if isinstance(record.get("measurement"), dict) else {}
    limits = record.get("limits") or {}
    residual = record.get("residual_um")
    out = []
    verified = tier in VERIFIED
    no_image = not verified and "reference_image" in record and not record["reference_image"] and record.get("unit") in LAYER_UNITS
    proposed = "proposed_unverified" in codes
    if no_image:
        out.append("No image of the layer's own was found. Give --reference IMAGE, or keep tissue_hires_image.png in the "
                   "folder: without it this layer cannot reach a tier.")
    if tier != "nucleus_verified" and record.get("nucleus_positions") is False and record.get("unit") in ("cell", "cells"):
        out.append("Only cell centres were given, so the nucleus-level test did not run and this layer cannot reach "
                   "nucleus_verified. To run it, put nucleus_boundaries.parquet (or .csv.gz or .csv, with the columns cell_id, "
                   "vertex_x and vertex_y in micrometres, for at least half of the cells) beside the cell table. The file is "
                   "looked for only when the table is read as a Xenium cell table: columns x_centroid and y_centroid, or "
                   "--platform xenium.")
    if proposed:
        out.append(_review(record))
    if not verified:
        covered, needs = block.get("covered_share"), block.get("needs") or {}
        passed, need = _passed(block), needs.get("passed_share")
        short = covered is not None and needs.get("covered_share") is not None and covered < needs["covered_share"]
        if short:
            out.append(f"The tier was refused for lack of readable tissue (the covered share is {covered:.2f} and the tier needs "
                       f"{needs['covered_share']:.2f}), not because the placement is known to be wrong. A reference image of the "
                       "layer's own, or an image with more tissue in focus, gives the measurement more to read.")
        elif (residual is None or "not_measured" in codes) and not no_image:
            out.append("No part of the section could be read against the image, so the tier was refused for lack of readable "
                       "tissue, not because the placement is known to be wrong. Check that the layer and the image show the same "
                       "section and that the pixel sizes are right.")
        elif not (no_image or proposed):
            if residual is not None and limits.get("tissue_um") is not None and residual > limits["tissue_um"]:
                out.append(f"The error measured on tissue the fit did not see is {residual:.1f} um, above the "
                           f"{limits['tissue_um']:g} um limit for a tissue tier. {_correct(record)}")
            elif passed is not None and need is not None and passed < need:
                out.append(f"Too few windows agree with the image (the passed share is {passed:.2f} and the tier needs "
                           f"{need:.2f}). {_correct(record)}")
    if "checks_disagree" in codes:
        gap = _checked_against(record)
        if record.get("project"):
            out.append("A supplied alignment or image match places the layer more than the tissue limit from the kept placement"
                       f"{gap}. Open the review app and compare the two on the overlay, and keep the one that lies on the tissue.")
        else:
            out.append(f"A supplied alignment or image match places the layer more than the tissue limit from this transform{gap}.")
    if "cross_check_disagrees" in codes:
        cross = block.get("cross_check") or {}
        gap = f" by {cross['gap_um']:g} um" if cross.get("gap_um") is not None else ""
        out.append(f"A second read of the nuclei, independent of the detector, found an offset that differs{gap} from the offset "
                   "that set the tier. Look at the overlay before relying on the tier.")
    reference = record.get("reference_image") or {}
    if str(reference.get("pixel_size_from") or "").startswith("estimated"):
        out.append("The reference image's pixel size was estimated from the match to the H&E, not declared. Give it with "
                   "--reference-um-per-px if you know it.")
    if "pixel_size" in codes:
        scale = (block.get("implied_frame") or {}).get("scale")
        shown = f" of {scale:g}" if scale is not None else ""
        out.append(f"The placement implies a scale{shown} between the layer's micrometres and the image's, which is 1 when both "
                   "pixel sizes are right. Check --um-per-px, --reference-um-per-px and --coordinate-um-per-px against the "
                   "files' own metadata.")
    if any(str(n).startswith(PIXEL_NOTE) for n in record.get("notes") or []):
        out.append("Two pixel sizes disagree (see the section's notes). Give the right one with --um-per-px for the H&E image "
                   "or --reference-um-per-px for the layer's image.")
    if not out and (tier not in VERIFIED or record.get("status") == "needs_review") and record.get("project"):
        out.append(f"Open the review app (tissuetie serve {record['project']}) and check the placement on the overlay before "
                   "using this section.")
    return list(dict.fromkeys(out))


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text()) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


def merged(root, doc: dict, measurement: dict | None = None) -> dict:
    measurement = measurement or {}
    out = {**doc, "project": str(root), "notes": measurement.get("notes") or [],
           "cross_checks": measurement.get("cross_checks") or [], "measurement": measurement.get("measurement") or {},
           "needs_review": measurement.get("needs_review") or []}
    if measurement:
        out["reference_image"] = measurement.get("reference_image")
        out["nucleus_positions"] = measurement.get("nucleus") is not None
    if doc.get("source") == "manual":
        out["notes"], out["needs_review"], out["measurement"] = [], [], {}
        out.pop("reference_image", None)
        out.pop("nucleus_positions", None)
    return out


def for_pair(root, section: str, layer: str, doc: dict | None = None) -> list[str]:
    folder = Path(root) / "sections" / section / layer
    doc = doc or _read(folder / "transform.json")
    if not doc:
        return []
    return next_steps(merged(root, doc, _read(folder / "measurement.json")))
