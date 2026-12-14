import json
import os
from pathlib import Path

from .. import __version__, config
from ..inputs import InputError, detect, read_molecular
from ..project import PROJECT_FILE, ProjectError, pair_files, read_project
from ..pyramid import PixelSizeError, measured_um_per_px, pixel_size_disagreements, pixel_sizes
from .errors import Invalid, NotFound
from .imports import FORMATS
from .pairs import api_tier, needs_person, now, project_id, read_json, status_of

REGISTRY = "projects.json"
LAYER_LABELS = {"visium": "Visium spots", "visium_hd": "Visium HD bins", "xenium": "Xenium cells", "cell_table": "Cell table", "unknown": "Molecular layer"}
IMAGE_SUFFIXES = {".tif", ".tiff", ".png", ".jpg", ".jpeg", ".svs", ".ndpi", ".btf"}
CELL_NAMES = ("cells.parquet", "cells.csv.gz", "cells.csv")


def registry_path() -> Path:
    return config.user_config_dir() / REGISTRY


def registered() -> list[str]:
    doc = read_json(registry_path())
    return [p for p in (doc or {}).get("projects", []) if (Path(p) / PROJECT_FILE).is_file()]


def register(root: Path) -> None:
    paths = [str(Path(root).resolve())] + [p for p in registered() if p != str(Path(root).resolve())]
    path = registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"projects": paths[:40]}, indent=1))


def find(project: str) -> Path:
    for p in registered():
        if project_id(Path(p)) == project:
            return Path(p)
    raise NotFound(f"There is no open project {project}.")


def info(root: Path) -> dict:
    root = Path(root)
    project = read_project(root)
    lim = config.limits(root)
    counts = {"nucleus_verified": 0, "tissue_verified": 0, "region_level": 0, "pending": 0, "needs_review": 0}
    layers = {}
    for e in project["pairs"]:
        folder = root / "sections" / e["section"] / e["layer"]
        doc = read_json(pair_files(folder)[0])
        if doc is None:
            continue
        tier = api_tier(doc, lim)
        counts[tier] += 1
        if needs_person(status_of(doc, read_json(folder / "decision.json")), tier, doc):
            counts["needs_review"] += 1
        layers.setdefault(e["layer"], {"id": e["layer"], "unit": doc["unit"], "platform": e["platform"],
                                       "label": LAYER_LABELS.get(e["platform"], e["platform"])})
    platforms = {v["platform"] for v in layers.values()}
    return {"id": project_id(root), "name": project["name"], "path": str(root.resolve()),
            "platform": next(iter(platforms)) if len(platforms) == 1 else "unknown", "layers": list(layers.values()),
            "n_sections": sum(counts[t] for t in ("nucleus_verified", "tissue_verified", "region_level", "pending")),
            "counts": counts, "display_images": bool(project.get("display_images", True)), "limits": lim,
            "updated_at": project.get("updated_at") or project.get("created_at") or now()}


def open_project(path: str) -> dict:
    root = Path(path).expanduser()
    if not (root / PROJECT_FILE).is_file():
        raise Invalid(f"{root} holds no TissueTie project.")
    try:
        out = info(root)
    except (ProjectError, ValueError, KeyError) as exc:
        raise Invalid(f"{root} cannot be read as a project: {exc}") from None
    register(root)
    return out


def listing(path: str | None) -> dict:
    p = Path(path).expanduser() if path else Path.home()
    if not p.is_dir():
        raise NotFound(f"{p} is not a folder.")
    entries = []
    try:
        children = sorted(p.iterdir(), key=lambda c: (not c.is_dir(), c.name.lower()))
    except OSError as exc:
        raise Invalid(f"{p} cannot be listed: {exc.strerror or exc}") from None
    for c in children:
        if c.name.startswith("."):
            continue
        try:
            if c.is_dir():
                role = "project" if (c / PROJECT_FILE).is_file() else \
                    "visium_folder" if (c / "spatial").is_dir() else "xenium_folder" if any((c / n).is_file() for n in CELL_NAMES) else None
                entries.append({"name": c.name, "kind": "dir", "size": None, "role": role})
            else:
                entries.append({"name": c.name, "kind": "file", "size": c.stat().st_size, "role": file_role(c)})
        except OSError:
            continue
    return {"path": str(p), "parent": str(p.parent) if p.parent != p else None, "entries": entries}


def file_role(path: Path) -> str | None:
    name = path.name.lower()
    if path.suffix.lower() in IMAGE_SUFFIXES:
        return "tissue_image"
    if "tissue_positions" in name or name.startswith("spatial_positions"):
        return "positions"
    if name in CELL_NAMES:
        return "cells"
    if name == "scalefactors_json.json":
        return "scale_factors"
    if name.endswith("_matrix.h5") or name.endswith(".mtx") or name.endswith(".mtx.gz"):
        return "counts"
    if name.endswith("_alignment.csv") or name.endswith(".json") and "loupe" in name:
        return "alignment_file"
    return None


def _file(path, role, label, ok, note=None):
    return {"path": str(path), "role": role, "label": label, "ok": ok, "note": note}


def inspect(body: dict) -> dict:
    mols_in = body.get("molecular")
    if not isinstance(mols_in, list) or not all(isinstance(m, str) for m in mols_in):
        raise Invalid("The molecular data must be a list of paths.", {"molecular": "needs a list of paths"})
    files, problems = [], []
    um = None
    platform, unit = "unknown", None
    image = body.get("tissue_image")
    if image:
        p = Path(image).expanduser()
        if not p.is_file():
            files.append(_file(p, "tissue_image", p.name, False, "This file does not exist."))
            problems.append(f"The tissue image {p} does not exist.")
        else:
            found = None
            if p.suffix.lower() in (".tif", ".tiff"):
                try:
                    import tifffile

                    with tifffile.TiffFile(p) as tif:
                        found = measured_um_per_px(tif)
                        differ = pixel_size_disagreements(pixel_sizes(tif))
                except PixelSizeError as exc:
                    problems.append(str(exc))
                except Exception as exc:
                    problems.append(f"The tissue image {p.name} cannot be read: {str(exc).splitlines()[0] if str(exc) else 'unreadable'}.")
            if found and found[0]:
                um = {"value": found[0], "source": found[1] or "the image file"}
                note = f"{found[0]:.3g} um per pixel from the file"
                if differ:
                    note += ". Pixel size disagreement: " + "; ".join(differ) + "."
                files.append(_file(p, "tissue_image", p.name, True, note))
            else:
                files.append(_file(p, "tissue_image", p.name, False, "The file carries no pixel size."))
                problems.append(f"The tissue image {p.name} carries no pixel size, so lengths cannot be measured on it.")
    else:
        problems.append("No tissue image was chosen.")
    mols = body.get("molecular") or []
    if not mols:
        problems.append("No molecular data was chosen.")
    for m in mols:
        mp = Path(m).expanduser()
        if not mp.exists():
            files.append(_file(mp, "other", mp.name, False, "This path does not exist."))
            problems.append(f"The molecular data {mp} does not exist.")
            continue
        try:
            kind = detect(mp)
            mol = read_molecular(mp)
        except InputError as exc:
            files.append(_file(mp, "other", mp.name, False, str(exc)))
            problems.append(str(exc))
            continue
        except Exception as exc:
            files.append(_file(mp, "other", mp.name, False, "This could not be read."))
            problems.append(f"{mp.name} could not be read: {str(exc).splitlines()[0] if str(exc) else 'unreadable'}.")
            continue
        platform = kind
        unit = "spot" if mol.unit == "spots" else "cell" if mol.unit == "cells" else mol.unit
        role = "cells" if kind in ("xenium", "cell_table") else "positions"
        files.append(_file(mp, role, mp.name, True, f"{len(mol.xy)} {mol.unit}, {kind}"))
        if not um and mol.files and getattr(mol.files, "um_per_px", None):
            pass
    for key, role in (("reference_image", "reference_image"), ("alignment_file", "alignment_file")):
        v = body.get(key)
        if v:
            p = Path(v).expanduser()
            files.append(_file(p, role, p.name, p.is_file(), None if p.is_file() else "This file does not exist."))
            if not p.is_file():
                problems.append(f"The {key.replace('_', ' ')} {p} does not exist.")
    return {"platform": platform, "unit": unit, "ready": not problems, "files": files, "tissue_um_per_px": um,
            "problems": problems}


def server_info() -> dict:
    return {"name": "tissuetie", "version": __version__, "config_file": str(config.target(None)),
            "user_config_file": str(config.user_file()),
            "capabilities": {"residual_map": True, "import_formats": list(FORMATS), "export_kinds": ["transforms", "explorer_csv", "summary"]},
            "development": None}
