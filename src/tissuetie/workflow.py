import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

from . import audit, config, cost as costs, threads
from .inputs import InputError, check_coordinate_unit, crop_note, detect, read_molecular
from .overlay import FILE_NAME, display_allowed, write_overlay
from .project import measurement_document, pair_files, record_from_doc, transform_document, write_pair, write_project
from .propose import entry, nucleus_layer, readers
from .propose.supplied import NOTE_PREFIXES, PIXEL_NOTE, UNIT_NOTE
from .pyramid import PixelSizeError, missing_pixel_size, pixel_size_disagreements, pixel_sizes
from .settings import Settings

try:
    import resource
except ImportError:
    resource = None

RESIDUAL_KEYS = ("residual_p90_um", "residual_um", "unseen_p90_um")


def stem(path: Path) -> str:
    name = path.name
    for ext in (".ome.tiff", ".ome.tif", ".tiff", ".tif", ".png", ".jpg", ".jpeg"):
        if name.lower().endswith(ext):
            return name[:-len(ext)]
    return path.stem


def _fixed_um_per_px(ref: dict, declared: float | None) -> float | None:
    if ref.get("um_per_px"):
        return float(ref["um_per_px"]) / float(ref.get("reduction") or 1.0)
    return declared


def _given(value):
    return None if value is None else str(value)


def _layer_um_per_px(mol, declared) -> float | None:
    if declared not in (None, 1, 1.0):
        return float(declared)
    return float(mol.layer_um_per_px) if mol.platform in ("visium", "visium_hd") and mol.layer_um_per_px else None


def _resolved(value):
    return None if value is None else str(Path(value).resolve())


def peak_rss_mb() -> float | None:
    if resource is None:
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1 << 20) if sys.platform == "darwin" else peak / 1024, 1)


def image_pixel_size(image: Path, declared: float | None) -> tuple[float, str, list[str]]:
    """The tissue image's micrometres per pixel, where it came from, and any disagreement of over 1 percent between the
    sources the file declares and the value given. A file with no pixel size and none given is refused."""
    found = {}
    if image.suffix.lower() in (".tif", ".tiff", ".btf"):
        import tifffile

        try:
            with tifffile.TiffFile(image) as tif:
                found = pixel_sizes(tif)
        except (OSError, ValueError) as exc:
            if isinstance(exc, PixelSizeError):
                raise
            raise InputError(f"{image.name}: cannot be read as a TIFF ({exc}). Convert it to a pyramidal OME-TIFF, PNG or JPEG.") from None
    sources = dict(found)
    if declared is not None:
        sources["declared"] = float(declared)
    if not sources:
        raise PixelSizeError(missing_pixel_size(image.name))
    notes = [f"{PIXEL_NOTE}{d} (image {image.name})." for d in pixel_size_disagreements(sources)]
    if declared is not None:
        return float(declared), "declared", notes
    first = next(iter(found))
    return found[first], first, notes


def image_extent_um(image: Path, um_per_px: float) -> tuple[float, float]:
    if image.suffix.lower() in (".tif", ".tiff", ".btf"):
        import tifffile

        with tifffile.TiffFile(image) as tif:
            series = tif.series[0]
            width, height = series.shape[series.axes.index("X")], series.shape[series.axes.index("Y")]
    else:
        from PIL import Image

        with Image.open(image) as img:
            width, height = img.size
    return width * um_per_px, height * um_per_px


def _wrap(section: str, step: str, exc: Exception) -> InputError:
    return InputError(f"{section}: {step}: {exc}")


def align_pair(out, *, molecular, image, settings: Settings | None = None, um_per_px=None, reference=None,
               reference_um_per_px=None, reference_kind=None, alignment=None, platform=None, unit=None, pairing=None,
               section=None, layer=None, subject=None, group=None, elastic=False, seed=0, log=None, why=None,
               table=None, scalefactors=None, coordinate_um_per_px=None, bin_size=None, overlay=True, hash_mode="auto", hash_limit_gb=audit.DEFAULT_LIMIT_BYTES / 2**30,
               pixel_size_confirmed=False, allow_warp=None) -> dict:
    """Aligns one section's molecular layer to its tissue image and writes the pair into the project folder OUT."""
    settings = settings or Settings()
    allowed = bool(config.values(Path(out))["methods.allow_warp"]) if allow_warp is None else bool(allow_warp)
    log = log or (lambda m: print(m, file=sys.stderr))
    image = Path(image)
    section, layer = section or stem(image), layer or "layer"
    started = time.perf_counter()
    costs.reset()
    if not image.is_file():
        raise InputError(f"{section}: reading the tissue image: {image} does not exist. Check the path given with --image.")
    try:
        with costs.stage("read_inputs"):
            mol = read_molecular(molecular, platform=platform, reference_image=reference, reference_um_per_px=reference_um_per_px,
                                 reference_kind=reference_kind, alignment_file=alignment, unit=unit, pairing=pairing,
                                 table_name=table, scalefactors_file=scalefactors,
                                 coordinate_um_per_px=coordinate_um_per_px, bin_size_um=bin_size)
    except (InputError, readers.ReaderError, ValueError, OSError) as exc:
        raise _wrap(section, "reading the molecular data", exc) from None
    for note in mol.notes:
        log(f"{section}: {note}")
    log(f"{section}: aligning {len(mol.xy)} {mol.unit} ({mol.platform}) to {image.name}")
    try:
        he_um, _, image_notes = image_pixel_size(image, um_per_px)
        check_coordinate_unit(mol, image_extent_um(image, he_um))
        found = {}

        def opened(pyr, outcome):
            found["crop"] = crop_note(mol, (pyr.width * pyr.um_per_px, pyr.height * pyr.um_per_px))
            if overlay:
                try:
                    with costs.stage("overlay"):
                        found["overlay"] = write_overlay(Path(out) / "sections" / section / layer / FILE_NAME, pyr, outcome["transform"],
                                                         mol.xy, display=display_allowed(out), seed=seed)
                except (OSError, ValueError) as exc:
                    found["overlay_error"] = f"the overlay picture was not written ({' '.join(str(exc).split())[:150]})"

        with costs.stage("nucleus_layer"):
            nuclei, nuclei_file = nucleus_layer.read_beside(mol.sources, len(mol.xy)) if mol.platform == "xenium" else (None, None)
        if nuclei_file:
            log(f"{section}: {len(nuclei)} nucleus centroids from {nuclei_file} verify the placement at nucleus level")
        outcome = entry.align(mol.xy, None, image, he_um_per_px=um_per_px, nuclei_positions=nuclei, pairing=mol.pairing, unit=mol.unit,
                              settings=settings, seed=seed, elastic=elastic, supplied_files=mol.files, on_open=opened,
                              pixel_size_confirmed=pixel_size_confirmed, allow_warp=allowed)
    except (InputError, readers.ReaderError, ValueError, OSError) as exc:
        raise _wrap(section, "aligning", exc) from None
    notes = outcome.setdefault("notes", [])
    notes.extend(n for n in image_notes + [n for n in mol.notes if n.startswith((PIXEL_NOTE, UNIT_NOTE))] if n not in notes)
    if found.get("overlay"):
        o = found["overlay"]
        log(f"{section}: overlay picture of {o['points_drawn']} of {o['points_total']} points over the {o['background']} written to {o['path']}")
    if found.get("overlay_error"):
        notes.append(found["overlay_error"])
        log(f"{section}: {found['overlay_error']}")
    if found.get("crop"):
        notes.append(found["crop"])
        log(f"{section}: {found['crop']}")
    for note in notes:
        if note.startswith(NOTE_PREFIXES):
            log(f"{section}: {note}")
    previous = _previous_inputs(out, section, layer)
    with costs.stage("hash_inputs"):
        inputs = audit.inputs_of([image, *mol.sources, mol.files.reference_image, mol.files.explorer_alignment,
                                  mol.files.keypoints, mol.files.loupe, _resolved(reference), _resolved(alignment)],
                                 hash_mode, int(hash_limit_gb * 2**30), previous)
    cost = {"wall_s": round(time.perf_counter() - started, 1), "peak_rss_mb": peak_rss_mb(),
            "peak_rss_basis": "peak resident memory of the process so far", "stages": costs.stages()}
    run = audit.run_record(seed=seed, settings={**asdict(settings), "elastic": elastic, "config": config.values(Path(out))},
                           threads=dict(threads.STATE), hash_mode=hash_mode, hash_limit_gb=hash_limit_gb)
    with costs.stage("write_outputs"):
        doc = write_pair(out, section, layer, outcome, settings, mol.unit, cost,
                         audit={"inputs": inputs, "run": run}, why=why)
    ref = outcome.get("reference_image") or {}
    with costs.stage("write_outputs"):
        write_project(out, {"section": section, "layer": layer, "platform": mol.platform, "unit": mol.unit,
                            "pairing": mol.pairing, "n_points": int(len(mol.xy)), "subject": subject, "group": group,
                            "tissue_image": str(image.resolve()), "tissue_image_given": str(image), "tissue_um_per_px_declared": um_per_px,
                            "molecular": str(Path(molecular).resolve()), "molecular_given": str(molecular),
                            "layer_um_per_px": _layer_um_per_px(mol, coordinate_um_per_px),
                            "reference_image": _resolved(reference), "reference_image_given": _given(reference),
                            "reference_kind": reference_kind, "reference_um_per_px_declared": reference_um_per_px,
                            "alignment_file": _resolved(alignment), "alignment_file_given": _given(alignment), "platform_declared": platform,
                            "unit_declared": unit, "pairing_declared": pairing, "table_declared": table, "scalefactors_file": _resolved(scalefactors), "scalefactors_file_given": _given(scalefactors), "coordinate_um_per_px_declared": coordinate_um_per_px, "bin_size_declared": bin_size, "seed": seed, "elastic": elastic, "pixel_size_confirmed": bool(pixel_size_confirmed),
                            "he_um_per_px": outcome["he_um_per_px"],
                            "reference_um_per_px": _fixed_um_per_px(ref, reference_um_per_px) or mol.fixed_um_per_px,
                            "inputs": inputs}, settings, run)
    return doc


def _previous_inputs(out, section: str, layer: str) -> list:
    path = pair_files(Path(out) / "sections" / section / layer)[0]
    try:
        return (json.loads(path.read_text()).get("audit") or {}).get("inputs") or []
    except (OSError, ValueError):
        return []


def _transform_record(source: str, mol, he_um: float, fixed_um: float | None) -> tuple[dict, str, str]:
    """A transform that already exists, as a layer-to-image record: a TissueTie record (JSON), a Xenium Explorer
    alignment matrix (a 3 by 3 CSV, H&E pixels to Xenium pixels) or six numbers a, b, tx, c, d, ty in micrometres."""
    import json

    from .propose.supplied import explorer_candidates

    parts = source.split(",")
    if len(parts) == 6 and not Path(source).exists():
        try:
            nums = [float(p) for p in parts]
        except ValueError:
            raise InputError(f"{source!r} is neither a file nor six numbers. Give a file, or a, b, tx, c, d, ty in micrometres.") from None
        return ({"matrix": np.vstack([np.array(nums).reshape(2, 3), [0, 0, 1]]).tolist()},
                "six numbers given, layer micrometres to tissue micrometres", "independent")
    path = Path(source)
    if not path.is_file():
        raise InputError(f"{source} does not exist. Give a TissueTie record, an Explorer alignment CSV, or six numbers a, b, tx, c, d, ty.")
    if readers.is_json(path):
        try:
            doc = json.loads(readers.read_json_text(path))
        except (OSError, ValueError) as exc:
            raise InputError(f"{path.name}: is not readable JSON ({exc}). Give a transform.json that TissueTie wrote.") from None
        if isinstance(doc.get("oligo"), (str, list)):
            raise InputError(f"{path.name}: is a Space Ranger or Loupe alignment file, which `check` does not read as a "
                             "transform. Align with --alignment, which measures it as one candidate, or give an Explorer matrix.")
        rec = doc.get("transform_record") or record_from_doc(doc)
        if rec is None:
            raise InputError(f"{path.name}: holds no matrix. Give a transform.json or an exported transform that TissueTie wrote.")
        return rec, f"TissueTie record {path.name}", "report_only" if doc.get("source") == "proposed" else (
            "independent" if doc.get("source") == "supplied" else "unknown")
    matrix = readers.read_explorer_matrix(path)
    if not fixed_um:
        raise InputError(f"{path.name}: an Explorer alignment needs the Xenium image's pixel size. Give --reference-um-per-px "
                         "(0.2125 for Xenium) or check from the Xenium folder that holds experiment.xenium.")
    cand = explorer_candidates(matrix, fixed_um, he_um)[0]
    return cand.transform, f"Explorer alignment {path.name}", "independent"


EXPLORER_PATTERN = "*imagealignment.csv"


def _explorer_files(folders, stem_prefix: str = "") -> list[Path]:
    found = {p.resolve() for f in folders if f.is_dir() for p in f.glob(EXPLORER_PATTERN) if p.is_file() and p.name.startswith(stem_prefix)}
    return sorted(found)


def _is_xenium_folder(molecular) -> bool:
    path = Path(molecular)
    if not path.is_dir():
        return False
    try:
        return detect(path) == "xenium" or (path / "experiment.xenium").is_file()
    except InputError:
        return False


def find_explorer_alignment(molecular, image) -> tuple[Path, str]:
    """The one Xenium Explorer alignment CSV to check when `check` is given none: in the Xenium folder, else beside the image.
    Raises InputError, saying what was looked for and found, when there is none or more than one at the first place that has any."""
    if not _is_xenium_folder(molecular):
        raise InputError("No transform was given, and it can be left out only when --molecular is a Xenium output folder. "
                         "Give a transform.json, an Explorer alignment CSV or six numbers a,b,tx,c,d,ty as the first argument.")
    folder, image = Path(molecular), Path(image)
    places = [(f"the Xenium folder {folder}", _explorer_files([folder, folder / "outs"]), "found in the Xenium folder")]
    beside = _explorer_files([image.parent], stem(image)) or _explorer_files([image.parent])
    places.append((f"the image's folder {image.parent}", beside, "found beside the image"))
    explicit = f"tissuetie check ALIGNMENT.csv --molecular {molecular} --image {image}"
    for name, files, where in places:
        if len(files) == 1:
            return files[0], where
        if files:
            raise InputError(f"No transform was given and {len(files)} Explorer alignment CSVs match {EXPLORER_PATTERN} in {name}: "
                             f"{', '.join(f.name for f in files)}. Give the one to check as the first argument: {explicit}.")
    raise InputError(f"No transform was given and no Explorer alignment CSV matching {EXPLORER_PATTERN} was found in "
                     f"{' or in '.join(name for name, _, _ in places)}. Give the alignment as the first argument, a TissueTie "
                     f"transform.json or six numbers: {explicit}.")


def check_pair(transform: str | None = None, *, molecular, image, settings: Settings | None = None, um_per_px=None, reference=None,
               reference_um_per_px=None, reference_kind=None, platform=None, unit=None, pairing=None, section=None,
               layer=None, seed=0, log=None, table=None, scalefactors=None, coordinate_um_per_px=None,
               bin_size=None, detail=False) -> dict:
    """Measures a transform that already exists, with the measurement `align` uses and without proposing anything."""
    settings = settings or Settings()
    log = log or (lambda m: print(m, file=sys.stderr))
    image = Path(image)
    section, layer = section or stem(image), layer or "layer"
    started = time.perf_counter()
    if not image.is_file():
        raise InputError(f"{section}: reading the tissue image: {image} does not exist. Check the path given with --image.")
    try:
        if transform is None:
            found, where = find_explorer_alignment(molecular, image)
            transform = str(found)
            log(f"{section}: checking the Explorer alignment {found}, {where}")
        mol = read_molecular(molecular, platform=platform, reference_image=reference, reference_um_per_px=reference_um_per_px,
                             reference_kind=reference_kind, unit=unit, pairing=pairing, table_name=table,
                             scalefactors_file=scalefactors, coordinate_um_per_px=coordinate_um_per_px, bin_size_um=bin_size)
        he_um, _, image_notes = image_pixel_size(image, um_per_px)
        check_coordinate_unit(mol, image_extent_um(image, he_um))
        fixed = reference_um_per_px or mol.fixed_um_per_px
        record, label, independence = _transform_record(transform, mol, he_um, fixed)
        nuclei, nuclei_file = nucleus_layer.read_beside(mol.sources, len(mol.xy)) if mol.platform == "xenium" else (None, None)
        if nuclei_file:
            log(f"{section}: {len(nuclei)} nucleus centroids from {nuclei_file} verify the placement at nucleus level")
        outcome = entry.align(mol.xy, None, image, he_um_per_px=um_per_px, nuclei_positions=nuclei, pairing=mol.pairing, unit=mol.unit,
                              settings=settings, seed=seed, start=record, search=False,
                              start_source="fit" if independence == "report_only" else "supplied",
                              supplied_files=mol.files)
    except (InputError, readers.ReaderError, ValueError, OSError) as exc:
        raise _wrap(section, "checking the transform", exc) from None
    result = outcome["result"]
    residual = next((result[k] for k in RESIDUAL_KEYS if result.get(k) is not None), None)
    notes = image_notes + [n for n in outcome.get("notes", []) if n.startswith(NOTE_PREFIXES)]
    out = {"section": section, "layer": layer, "tier": result.get("tier") or "pending", "residual_um": residual,
            "n": result.get("n_landmarks"), "basis": result.get("landmarks"), "transform": label, "limits": {
                "nucleus_um": settings.nucleus_residual_um, "tissue_um": settings.tissue_residual_um},
            "notes": notes, "unit": mol.unit, "reference_image": outcome.get("reference_image"),
            "independence": independence, "nucleus_positions": nuclei is not None, "wall_s": round(time.perf_counter() - started, 1), "peak_rss_mb": peak_rss_mb()}
    if detail:
        out["detail"] = {"record": transform_document(section, layer, mol.unit, outcome, settings),
                         "measurement": measurement_document(outcome),
                         "inputs": audit.inputs_of([image, *mol.sources, _resolved(transform) if Path(transform).is_file() else None,
                                                    mol.files.reference_image, _resolved(reference)])}
    return out
