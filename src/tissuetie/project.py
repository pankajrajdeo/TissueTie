import datetime
import json
import shutil
import uuid
from pathlib import Path

import numpy as np
import pandas as pd

from . import __version__, advice, config
from .files import locked, staged
from .frames import doc_fields, record_from_doc
from . import audit as audit_module
from .export import (COORDINATE_CONVENTION, EXPLORER_CONVENTION, ExportError, alignment_payload, explorer_matrix, plain, write_anndata,
                     write_geojson, write_spatialdata)
from .overlay import display_allowed
from .propose import readers
from .settings import REGION_LIMIT_UM, Settings

START = {"matrix": np.eye(3).tolist()}
PROJECT_FILE = "project.json"
SUMMARY_FILE = "summary.tsv"
REASON_CODES = {"pending": "pending", "marginal": "marginal", "large_warp": "large_warp",
                "disagreement": "checks_disagree"}
REASON_TEXT = {"pending": "No candidate was measured below the tissue limit on tissue the fit did not see.",
               "marginal": "The residual interval reaches past the nucleus limit.",
               "large_warp": "The non-rigid field moves many points by more than 5 um.",
               "not_measured": "The alignment could not be measured on this section, so it is not usable.",
               "proposed_unverified": "No candidate reached a tier; the best-ranked placement is proposed for review and is not verified.",
               "caution": "A footprint, coverage or on-tissue check of the layer fired.",
               "checks_disagree": "A supplied alignment disagrees with the kept one by more than the tissue limit.",
               "footprint_conflict": "The layer's footprint does not match the tissue in the image, so no tier is given however small the measured error.",
               "scale_conflict": "The scale the placement implies disagrees with the declared pixel size beyond the refusal limit, so no tier is given however small the measured error."}
CONFLICT_CODES = ("footprint_conflict", "scale_conflict")
SUMMARY_COLUMNS = ["project", "section", "layer", "subject", "group", "unit", "platform", "n_points", "tier",
                   "residual_um", "fitted_um", "proposer", "source", "kind", "status", "reasons", "review_status",
                   "wall_s", "peak_rss_mb", "pixel_size_notes", "next_steps"]
TIER_LABELS = {"nucleus_verified": "cell-accurate", "tissue_verified": "tissue-accurate", "region_level": "region only",
               "pending": "not usable yet"}
REGION_SUFFIX = "__region_only"
NOT_EXPORTED = "NOT_EXPORTED.txt"
MANIFEST = "revision.json"
REVISIONS = "revisions"
KEPT_REVISIONS = 3
PIXEL_NOTE = "Pixel size disagreement: "


class ProjectError(ValueError):
    pass


class ExportRefused(ProjectError):
    pass


def _reason_text(code: str, payload: dict) -> str:
    m = payload.get("measurement") or {}
    if code == "caution" and m.get("cautions"):
        return " ".join(m["cautions"])
    return m.get("reason") if code == "pending" and m.get("reason") else REASON_TEXT.get(code, code)


def effective_tier(doc: dict, limits: dict) -> str:
    """The tier a stored record earns: the tier its measurement stored. A record that holds none is pending, and a pending
    record is never region level, whatever residual it carries; only a record whose stored tier is region level is."""
    return doc.get("tier") or "pending"


def pending_cause(doc: dict, limits: dict) -> str:
    residual = doc.get("residual_um")
    for reason in doc.get("reasons") or []:
        if reason.get("code") in CONFLICT_CODES:
            return reason.get("text") or REASON_TEXT[reason["code"]]
    if residual is None:
        return "the alignment was not measured"
    if residual <= limits["region_um"]:
        return (f"the measurement earned no tier (the error on unseen tissue is {residual:.1f} um), and a pending record is "
                "never exported as region level")
    return f"the error on unseen tissue is {residual:.1f} um, above the {limits['region_um']:g} um region limit"


def pending_reason(section: str, layer: str, doc: dict, limits: dict) -> str:
    return (f"{section}/{layer}: not exported, because {pending_cause(doc, limits)}, so its tier is pending and its points "
            "must not be joined to the image. Correct it in the review app or run `tissuetie align` again, then export.")


def pair_files(folder: Path) -> tuple[Path, Path]:
    """The transform and measurement files a pair folder currently holds: those of the revision its manifest names, or the
    two files in the folder itself when it has no manifest."""
    folder = Path(folder)
    name = (_read(folder / MANIFEST) or {}).get("revision")
    if name:
        revision = folder / REVISIONS / name
        if (revision / "transform.json").is_file() and (revision / "measurement.json").is_file():
            return revision / "transform.json", revision / "measurement.json"
    return folder / "transform.json", folder / "measurement.json"


def switch_revision(folder: Path, name: str) -> None:
    with staged(Path(folder) / MANIFEST) as temp:
        temp.write_text(json.dumps({"revision": name, "at": now()}, indent=1))


def commit_revision(folder: Path, transform: dict, measurement: dict) -> str:
    """Writes TRANSFORM and MEASUREMENT as a new revision of the pair folder, each file staged, and then switches the one
    manifest to it. A failure before the switch leaves the previous revision the one that reads. The two files in the
    folder itself are then replaced by copies of the revision's, for readers that open them by name."""
    folder = Path(folder)
    name = f"{datetime.datetime.now(datetime.timezone.utc):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}"
    revision = folder / REVISIONS / name
    with locked(folder / MANIFEST):
        try:
            for file, doc in (("transform.json", transform), ("measurement.json", measurement)):
                with staged(revision / file) as temp:
                    temp.write_text(json.dumps(doc, indent=1, default=plain))
            switch_revision(folder, name)
        except BaseException:
            shutil.rmtree(revision, ignore_errors=True)
            raise
        for file in ("transform.json", "measurement.json"):
            with staged(folder / file) as temp:
                temp.write_bytes((revision / file).read_bytes())
        for old in sorted(p for p in (folder / REVISIONS).iterdir() if p.is_dir())[:-KEPT_REVISIONS]:
            shutil.rmtree(old, ignore_errors=True)
    return name


def _drop_revisions(folder: Path) -> None:
    (folder / MANIFEST).unlink(missing_ok=True)
    shutil.rmtree(folder / REVISIONS, ignore_errors=True)


def review_status(root: Path, section: str, layer: str) -> str | None:
    path = Path(root) / "sections" / section / layer / "decision.json"
    try:
        return json.loads(path.read_text()).get("decision") if path.is_file() else None
    except (OSError, ValueError):
        return None


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def _limits(settings: Settings, root: Path | None = None) -> dict:
    region = REGION_LIMIT_UM if root is None else config.limits(Path(root))["region_um"]
    return {"nucleus_um": settings.nucleus_residual_um, "tissue_um": settings.tissue_residual_um, "region_um": region}


def transform_document(section: str, layer: str, unit: str, outcome: dict, settings: Settings,
                       root: Path | None = None) -> dict:
    payload = alignment_payload(outcome, START, "fit")
    kept_kp = ((outcome.get("keypoints") or {}).get("kept") or {})
    reasons = [REASON_CODES.get(r, r) for r in outcome["needs_review"]]
    if payload["residual_p90_um"] is None and "not_measured" not in reasons:
        reasons.append("not_measured")
    verified = payload["tier"] in ("nucleus_verified", "tissue_verified")
    if verified:
        reasons = [r for r in reasons if r not in ("pending", "proposed_unverified")]
    elif "pending" not in reasons:
        reasons.insert(0, "pending")
    doc = {"section": section, "layer": layer, "unit": "spot" if unit == "spots" else "cell" if unit == "cells" else unit,
           "tier": payload["tier"], "residual_um": payload["residual_p90_um"], "fitted_um": kept_kp.get("fit_p90_um"),
           "proposer": outcome["proposer"],
           "source": "proposed" if outcome["kept"] or outcome["source"] != "supplied" else "supplied",
           "status": "verified" if verified and not reasons else "needs_review",
           "reasons": [{"code": c, "text": _reason_text(c, payload)} for c in reasons],
           "has_residual_map": bool((payload.get("measurement") or {}).get("window_map")),
           "measurement_kind": payload.get("landmarks"), "limits": _limits(settings, root), "measured_at": now(), "tissuetie_version": __version__}
    if not verified:
        doc["reason"] = payload.get("reason") or (payload.get("measurement") or {}).get("reason") or REASON_TEXT["pending"]
    doc.update(doc_fields(outcome["transform"]))
    return doc


def measurement_document(outcome: dict, cost: dict | None = None) -> dict:
    measurement = {k: v for k, v in alignment_payload(outcome, START, "fit").items()
                   if k not in ("matrix", "base_matrix", "warp", "post")}
    measurement.update(cost or {})
    return measurement


def write_pair(root: Path, section: str, layer: str, outcome: dict, settings: Settings, unit: str,
               cost: dict | None = None, audit: dict | None = None, why: str | None = None) -> dict:
    folder = Path(root) / "sections" / section / layer
    folder.mkdir(parents=True, exist_ok=True)
    doc = transform_document(section, layer, unit, outcome, settings, root)
    previous = _read(pair_files(folder)[0])
    old_decision = _read(folder / "decision.json")
    history = list((previous or {}).get("history") or [])
    by = (audit or {}).get("run", {}).get("by") or audit_module.user_name()
    history.append(audit_module.history_entry("re-run" if previous else "align", by, why, doc, old_decision))
    doc["history"] = history
    if audit:
        doc["audit"] = audit
    measurement = measurement_document(outcome, cost)
    with locked(folder / MANIFEST):
        (folder / "transform.json").write_text(json.dumps(doc, indent=1, default=plain))
        (folder / "measurement.json").write_text(json.dumps(measurement, indent=1, default=plain))
        _drop_revisions(folder)
    return doc


def _read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text()) if path.is_file() else None
    except (OSError, ValueError):
        return None


INPUT_KEYS = ("tissue_image", "molecular", "reference_image", "alignment_file", "scalefactors_file")


def _existing(entry: dict, key: str, root: Path) -> str | None:
    candidates = [entry.get(key), entry.get(f"{key}_given")]
    given = entry.get(f"{key}_given")
    if given and not Path(given).is_absolute():
        candidates += [Path(root) / given, Path(root).resolve().parent / given]
    return next((str(c) for c in candidates if c and Path(c).exists()), None)


def read_project(root: Path) -> dict:
    path = Path(root) / PROJECT_FILE
    if not path.is_file():
        raise ProjectError(f"{root} holds no {PROJECT_FILE}. Run `tissuetie align` first, or give the project folder it wrote.")
    project = json.loads(path.read_text())
    for entry in project.get("pairs", []):
        for key in INPUT_KEYS:
            if entry.get(key) and not Path(entry[key]).exists():
                found = _existing(entry, key, root)
                if found:
                    entry[key] = found
    return project


def write_project(root: Path, entry: dict, settings: Settings, run: dict | None = None) -> dict:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    path = root / PROJECT_FILE
    with locked(path):
        project = json.loads(path.read_text()) if path.is_file() else {"name": root.name, "created_at": now(), "pairs": []}
        project["pairs"] = [p for p in project["pairs"] if (p["section"], p["layer"]) != (entry["section"], entry["layer"])]
        project["pairs"].append(entry)
        project.update(updated_at=now(), tissuetie_version=__version__, limits=_limits(settings, root))
        if run:
            trail = project.setdefault("audit", {"runs": []})
            trail["versions"] = run["versions"]
            trail["runs"].append({**{k: v for k, v in run.items() if k != "versions"}, "section": entry["section"],
                                  "layer": entry["layer"]})
        with staged(path) as temp:
            temp.write_text(json.dumps(project, indent=1, default=plain))
        write_summary(root, project)
    return project


def read_record(root: Path, section: str, layer: str | None = None) -> dict:
    root = Path(root)
    pairs = read_project(root)["pairs"]
    found = [p for p in pairs if p["section"] == section and (layer is None or p["layer"] == layer)]
    if not found:
        names = ", ".join(f"{p['section']}/{p['layer']}" for p in pairs) or "none"
        raise ProjectError(f"the project has no section {section}" + (f" with layer {layer}" if layer else "") + f"; it holds {names}.")
    if len(found) > 1:
        raise ProjectError(f"section {section} has {len(found)} layers ({', '.join(p['layer'] for p in found)}). Give layer.")
    pair = found[0]
    try:
        doc = json.loads(pair_files(root / "sections" / section / pair["layer"])[0].read_text())
    except (OSError, ValueError):
        raise ProjectError(f"{section}/{pair['layer']}: the project holds no readable transform.json. Run `tissuetie align` again.") from None
    return {**doc, "tier": effective_tier(doc, config.limits(root)), "measured_tier": doc.get("tier")}


def _pair_docs(root: Path, project: dict, sections=None) -> list[tuple[dict, dict]]:
    out = []
    for p in project["pairs"]:
        if sections and p["section"] not in sections:
            continue
        out.append((p, json.loads(pair_files(root / "sections" / p["section"] / p["layer"])[0].read_text())))
    return out


def _measurement(root: Path, p: dict) -> dict:
    path = pair_files(root / "sections" / p["section"] / p["layer"])[1]
    try:
        return json.loads(path.read_text()) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


def summary_table(root: Path, project: dict, sections=None) -> pd.DataFrame:
    rows = []
    for p, d in _pair_docs(Path(root), project, sections):
        m = _measurement(Path(root), p)
        notes = [n[len(PIXEL_NOTE):] for n in m.get("notes") or [] if str(n).startswith(PIXEL_NOTE)]
        rows.append({"project": project["name"], "section": p["section"], "layer": p["layer"],
                     "subject": p.get("subject"), "group": p.get("group"), "unit": d["unit"],
                     "platform": p["platform"], "n_points": p["n_points"], "tier": d["tier"],
                     "residual_um": d["residual_um"], "fitted_um": d["fitted_um"], "proposer": d["proposer"],
                     "source": d["source"], "kind": "warp" if d.get("warp") else "affine", "status": d["status"],
                     "reasons": ";".join(r["code"] for r in d["reasons"]),
                     "review_status": review_status(root, p["section"], p["layer"]), "wall_s": m.get("wall_s"),
                     "peak_rss_mb": m.get("peak_rss_mb"), "pixel_size_notes": " ".join(notes) or None,
                     "next_steps": " | ".join(advice.next_steps(advice.merged(root, d, m))) or None})
    return pd.DataFrame(rows, columns=SUMMARY_COLUMNS)


def write_summary(root: Path, project: dict) -> None:
    table = summary_table(root, project)
    with staged(Path(root) / SUMMARY_FILE) as temp:
        table.to_csv(temp, sep="\t", index=False)


def export(root: Path, kind: str, out: Path | None = None, *, sections=None, fixed_um_per_px: float | None = None,
           table_format: str = "tsv", log=print, pairs=None) -> list[Path]:
    """Writes transforms, Explorer matrices or the summary. A pair whose tier is pending is never exported as a transform
    or a matrix: named in SECTIONS or PAIRS it is refused with the reason, otherwise it is left out and listed in
    NOT_EXPORTED.txt. A region-level pair is exported with __region_only in its file name and its tier inside."""
    root = Path(root)
    project = read_project(root)
    out = Path(out) if out else root / "exports"
    out.mkdir(parents=True, exist_ok=True)
    wanted = {tuple(i) for i in pairs} if pairs else None
    docs = [(p, d) for p, d in _pair_docs(root, project, sections) if wanted is None or (p["section"], p["layer"]) in wanted]
    if not docs:
        raise ProjectError("no section in the project matches. Name sections that `tissuetie align` wrote, or leave "
                           "--section out to export every section.")
    written = []
    if kind == "summary":
        table = summary_table(root, project, sections)
        if wanted is not None:
            table = table[[(s, l) in wanted for s, l in zip(table["section"], table["layer"])]]
        path = out / f"summary.{table_format}"
        if table_format == "json":
            path.write_text(table.to_json(orient="records", indent=1))
        else:
            table.to_csv(path, sep="\t" if table_format == "tsv" else ",", index=False)
        return [path]
    if kind == "report":
        from .report import write_project_report

        return [write_project_report(root, out / "report.html", [(p["section"], p["layer"]) for p, _ in docs])]
    if kind not in ("transforms", "explorer_csv", "anndata", "geojson", "spatialdata"):
        raise ProjectError(f"unknown export kind {kind!r}. Choose transforms, explorer_csv, anndata, geojson, spatialdata, summary or report.")
    limits = config.limits(root)
    named = bool(sections) or wanted is not None
    left_out = []
    for p, d in docs:
        tier = effective_tier(d, limits)
        label = f"{p['section']}/{p['layer']}"
        if tier == "pending":
            reason = pending_reason(p["section"], p["layer"], d, limits)
            if review_status(root, p["section"], p["layer"]) == "accepted":
                reason += " A person accepted it, but an acceptance does not change the measured tier."
            if named:
                raise ExportRefused(reason)
            left_out.append(reason)
            continue
        suffix = REGION_SUFFIX if tier == "region_level" else ""
        if kind == "transforms":
            doc = {**d, "tier": tier, "measured_tier": d.get("tier"), "tier_label": TIER_LABELS[tier],
                   "review_status": review_status(root, p["section"], p["layer"]), "coordinate_convention": COORDINATE_CONVENTION}
            path = out / f"{p['section']}_{p['layer']}{suffix}.json"
            path.write_text(json.dumps(doc, indent=1, default=plain))
            written.append(path)
            continue
        if kind in ("anndata", "geojson", "spatialdata"):
            try:
                if kind == "geojson":
                    written.append(write_geojson(root, out / f"{p['section']}_{p['layer']}{suffix}.geojson", p, d, tier))
                elif kind == "spatialdata":
                    written.append(write_spatialdata(root, out / f"{p['section']}_{p['layer']}{suffix}.zarr", p, d, tier,
                                                     display_allowed(root)))
                else:
                    written.append(write_anndata(root, out / f"{p['section']}_{p['layer']}{suffix}.h5ad", p, d, tier,
                                                 display_allowed(root)))
            except ExportError as exc:
                raise ProjectError(str(exc)) from None
            continue
        if d["unit"] != "cell":
            continue
        if d.get("warp"):
            log(f"{label}: a warp has no Explorer alignment matrix, so it was skipped. Export transforms instead, which hold the warp.")
            continue
        fixed = fixed_um_per_px or p.get("reference_um_per_px")
        if not fixed:
            log(f"{label}: the Xenium image's pixel size is unknown, so it was skipped. Give --fixed-um-per-px "
                "(0.2125 for Xenium) or align from the Xenium folder.")
            continue
        m = np.vstack([np.asarray(d["matrix"], float), [0, 0, 1]])
        path = out / f"{p['section']}_imagealignment{suffix}.csv"
        readers.write_explorer_matrix(path, explorer_matrix({"matrix": m}, p["he_um_per_px"], fixed))
        path.with_name(path.name + ".json").write_text(json.dumps({
            "tissuetie_version": __version__, "section": p["section"], "layer": p["layer"], "tier": tier,
            "he_um_per_px": p["he_um_per_px"], "fixed_um_per_px": fixed, "direction": "H&E pixels to Xenium pixels",
            "pixel_convention": EXPLORER_CONVENTION}, indent=1))
        written.append(path)
    if left_out:
        note = out / NOT_EXPORTED
        note.write_text("\n".join(left_out) + "\n")
        written.append(note)
        for line in left_out:
            log(line)
    if not [w for w in written if w.name != NOT_EXPORTED]:
        if left_out:
            raise ExportRefused(f"nothing was exported, because every section is pending. {left_out[0]}")
        raise ProjectError("the project holds no cell section with an Explorer matrix to export. Export transforms "
                           "instead, or align a Xenium cell table.")
    return written
