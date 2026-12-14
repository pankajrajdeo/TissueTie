import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .propose import readers
from .propose.supplied import PIXEL_NOTE, UNIT_NOTE, Files

PLATFORMS = ("visium", "visium_hd", "xenium", "cell_table")
CELL_TABLES = ("cells.parquet", "cells.csv.gz", "cells.csv")
POSITION_NAMES = ("tissue_positions.csv", "tissue_positions_list.csv", "tissue_positions.parquet")


class InputError(ValueError):
    pass


@dataclass
class Molecular:
    xy: np.ndarray
    platform: str
    unit: str
    pairing: str
    files: Files = field(default_factory=Files)
    notes: list = field(default_factory=list)
    fixed_um_per_px: float | None = None
    fixed_source: str | None = None
    layer_um_per_px: float | None = None
    sources: list = field(default_factory=list)
    unit_unstated: bool = False
    ids: list | None = None


def _first(folder: Path, names) -> Path | None:
    return next((folder / n for n in names if (folder / n).is_file()), None)


def _tables_in(folder: Path, token: str) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.is_file() and token in p.name.lower()
                  and p.name.lower().removesuffix(".gz").endswith((".csv", ".parquet")))


HD_DIRS = ("binned_outputs/square_*/spatial", "outs/binned_outputs/square_*/spatial", "square_*/spatial", "square_*")
BIN_NAME = re.compile(r"(\d+(?:\.\d+)?)\s*um", re.IGNORECASE)
SCALEFACTORS = ("scalefactors_json.json", "scalefactors_json.json.gz")


def _in_dir(sub: Path) -> list[Path]:
    found = _first(sub, tuple(n + g for n in POSITION_NAMES for g in ("", ".gz")))
    return [found] if found else _tables_in(sub, "tissue_positions")


def _prefix(positions: Path) -> str:
    name = positions.name
    at = name.lower().find("tissue_positions")
    return name[:at] if at > 0 else ""


def _beside(folder: Path, prefix: str, tails) -> Path | None:
    tails = (tails,) if isinstance(tails, str) else tails
    for tail in tails:
        for name in (prefix + tail, tail):
            if (folder / name).is_file():
                return folder / name
    found = [p for tail in tails for p in folder.iterdir() if p.is_file() and p.name.startswith(prefix) and p.name.endswith(tail)]
    return found[0] if len(found) == 1 else None


def _bin_of(positions: Path) -> float | None:
    for name in (positions.name, positions.parent.name, positions.parent.parent.name):
        hit = BIN_NAME.search(name)
        if hit:
            return float(hit.group(1))
    sf = _beside(positions.parent, _prefix(positions), SCALEFACTORS)
    try:
        return None if sf is None else readers.read_scalefactors(sf).get("bin_size_um")
    except readers.ReaderError:
        return None


def _choose_bin(folder: Path, candidates: list[Path], bin_size: float | None) -> tuple[Path, str | None]:
    if len(candidates) == 1:
        return candidates[0], None
    sized = [(_bin_of(c), c) for c in candidates]
    names = ", ".join(c.name for c in candidates[:6])
    if any(b is None for b, _ in sized):
        raise InputError(f"{folder}: holds {len(candidates)} positions tables ({names}) and their bin sizes are not known. Give "
                         "the table wanted as the file itself.")
    present = sorted({b for b, _ in sized})
    shown = ", ".join(f"{b:g}" for b in present)
    if bin_size is not None and bin_size not in present:
        raise InputError(f"{folder}: has no positions table for a bin size of {bin_size:g} um; it has {shown} um. Give --bin-size "
                         "with one of them.")
    chosen = bin_size if bin_size is not None else present[0]
    hit = [c for b, c in sized if b == chosen]
    if len(hit) > 1:
        raise InputError(f"{folder}: holds {len(hit)} positions tables for the bin size of {chosen:g} um ({', '.join(c.name for c in hit[:6])}). "
                         "Give the table wanted as the file itself.")
    how = "as asked with --bin-size" if bin_size is not None else f"the finest of {shown} um; --bin-size chooses another"
    return hit[0], f"Visium HD bin size {chosen:g} um used ({hit[0].parent.name}/{hit[0].name}), {how}."


def _positions_file(folder: Path, bin_size: float | None = None) -> tuple[Path | None, str | None]:
    for sub in (folder, folder / "spatial", folder / "outs" / "spatial"):
        found = _in_dir(sub) if sub.is_dir() else []
        if found:
            return _choose_bin(sub, found, bin_size)
    binned = [p for pattern in HD_DIRS for d in sorted(folder.glob(pattern)) if d.is_dir() for p in _in_dir(d)]
    return _choose_bin(folder, binned, bin_size) if binned else (None, None)


def _experiment_file(table: Path, given: Path | None = None) -> Path | None:
    folders = [given] if given is not None and given.is_dir() else []
    folders += [table.parent] + ([given.parent] if given is not None else []) + [table.parent.parent]
    for sub in folders:
        if (sub / "experiment.xenium").is_file():
            return sub / "experiment.xenium"
    return None


def _cell_table(folder: Path) -> Path | None:
    for sub in (folder, folder / "outs"):
        found = _first(sub, CELL_TABLES)
        if found:
            return found
    return None


def detect(path: Path) -> str:
    path = Path(path)
    if path.is_dir():
        if _positions_file(path)[0]:
            return "visium"
        if _cell_table(path):
            return "xenium"
        raise InputError(f"{path}: no Space Ranger tissue positions and no Xenium cells table were found in it. Give a Space Ranger or Xenium output folder, or a table with x and y in micrometres.")
    if not path.is_file():
        raise InputError(f"{path} does not exist. Check the path of the molecular data.")
    if readers.is_hdf5(path) or readers.is_spatialdata(path):
        return "cell_table"
    if "tissue_positions" in path.name.lower() or readers.looks_like_positions(path):
        return "visium"
    frame = _head(path)
    if {"pxl_row_in_fullres", "pxl_col_in_fullres"} <= set(frame.columns):
        return "visium"
    if {"x_centroid", "y_centroid"} <= set(frame.columns):
        return "xenium"
    return "cell_table"


def _head(path: Path) -> pd.DataFrame:
    if readers.is_gzip(path) and readers.is_parquet(path):
        return readers.read_parquet(path).head(0)
    if path.suffix == ".parquet":
        import pyarrow.parquet as pq

        return pq.ParquetFile(path).schema_arrow.empty_table().to_pandas()
    try:
        return pd.read_csv(path, nrows=1)
    except (OSError, ValueError) as exc:
        raise InputError(f"{path.name}: cannot be read as a table ({exc}). Give a CSV, TSV or parquet table.") from None


def _alignment_files(path: Path | None, files: Files) -> None:
    if path is None:
        return
    path = Path(path)
    if readers.is_json(path):
        files.loupe = path
        return
    head = _head(path) if path.suffix in (".csv", ".parquet") and not readers.is_gzip(path) else None
    if head is not None and {"fixedX", "fixedY"} <= set(head.columns):
        files.keypoints = path
    else:
        files.explorer_alignment = path


def _container(path: Path, *, platform, table, files, unit, pairing, coordinate_um_per_px) -> Molecular | None:
    if readers.is_spatialdata(path):
        got = readers.read_spatialdata(path, table)
    elif path.is_file() and readers.is_hdf5(path):
        got = readers.read_anndata(path, table)
    else:
        return None
    notes = list(got.notes)
    if got.scalefactors is not None:
        sf = got.scalefactors
        if got.positions is not None:
            um_full, how, found = readers.full_resolution_um_per_px(sf, got.positions)
            notes += [PIXEL_NOTE + n + "." for n in found]
            square = readers.lattice_step(got.positions) == 1
        else:
            um_full, how, square = sf["microns_per_pixel"], "microns_per_pixel", False
        kind = "visium_hd" if square or sf.get("bin_size_um") else "visium"
        notes.append(f"{UNIT_NOTE}pixels of {um_full:.5g} um ({how}), from the scale factors of library {got.library!r}.")
        inside = got.positions is not None and (got.positions["in_tissue"] == 1).any()
        keep = (got.positions["in_tissue"] == 1).to_numpy() if inside else np.ones(len(got.xy), bool)
        return Molecular(got.xy[keep] * um_full, kind, unit or ("bins" if kind == "visium_hd" else "spots"), pairing or "serial_section",
                         files, notes, layer_um_per_px=um_full, sources=[path], ids=got.positions["barcode"].to_numpy()[keep].tolist() if got.positions is not None else None)
    xy, unstated = got.xy, False
    if coordinate_um_per_px is not None:
        xy = xy * float(coordinate_um_per_px)
        notes.append(f"{UNIT_NOTE}{coordinate_um_per_px:.5g} um per coordinate unit, as given with --coordinate-um-per-px.")
    elif got.unit == "um":
        notes.append(f"{UNIT_NOTE}micrometres, as the file states.")
    elif got.unit == "px":
        raise readers.ReaderError(f"{path.name}: {readers.NO_PIXEL_SIZE}")
    else:
        unstated = True
    kind = platform if platform in ("xenium", "cell_table") else "cell_table"
    return Molecular(xy, kind, unit or "cells", pairing or ("same_section" if (unit or "cells") == "cells" else "serial_section"),
                     files, notes, layer_um_per_px=1.0, sources=[path], unit_unstated=unstated)


FIT_SLACK = 0.05


def _fits(lo: np.ndarray, hi: np.ndarray, extent: np.ndarray) -> bool:
    return bool((lo >= -FIT_SLACK * extent).all() and (hi <= extent * (1 + FIT_SLACK)).all())


def check_coordinate_unit(mol: Molecular, image_um: tuple[float, float]) -> None:
    if not mol.unit_unstated:
        return
    extent = np.asarray(image_um, float)
    lo, hi = mol.xy.min(axis=0), mol.xy.max(axis=0)
    name = Path(mol.sources[0]).name
    span = f"the positions span {hi[0] - lo[0]:.5g} by {hi[1] - lo[1]:.5g}"
    if _fits(lo, hi, extent):
        mol.notes.append(f"{UNIT_NOTE}not stated by the file; taken as micrometres because {span} and fit the image "
                         f"({extent[0]:.5g} by {extent[1]:.5g} um) in micrometres.")
    elif _fits(lo, hi, extent[::-1]):
        mol.notes.append(f"{UNIT_NOTE}not stated by the file; taken as micrometres because {span} and fit the image "
                         f"({extent[0]:.5g} by {extent[1]:.5g} um) in micrometres when its axes are swapped (fitted transposed); "
                         "the orientation is left to the proposers.")
    else:
        raise InputError(f"{name}: the unit of the coordinates is not stated and their range ({lo[0]:.5g} to {hi[0]:.5g} by "
                         f"{lo[1]:.5g} to {hi[1]:.5g}) does not fit the image ({extent[0]:.5g} by {extent[1]:.5g} um) in "
                         "micrometres, in either axis order, so micrometres are not assumed. Give --coordinate-um-per-px, the "
                         "micrometres per coordinate unit (1 for micrometres).")
    mol.unit_unstated = False


def read_molecular(path, *, platform: str | None = None, reference_image=None, reference_um_per_px=None,
                   reference_kind=None, alignment_file=None, unit: str | None = None,
                   pairing: str | None = None, table_name: str | None = None, scalefactors_file=None,
                   coordinate_um_per_px: float | None = None, bin_size_um: float | None = None) -> Molecular:
    path = Path(path)
    files = Files(reference_image=None if reference_image is None else Path(reference_image),
                  reference_um_per_px=reference_um_per_px, reference_kind=reference_kind)
    held = _container(path, platform=platform, table=table_name, files=files, unit=unit, pairing=pairing,
                     coordinate_um_per_px=coordinate_um_per_px) if path.exists() else None
    if held is not None:
        _alignment_files(alignment_file, files)
        return held
    kind = platform or detect(path)
    if kind not in PLATFORMS:
        raise InputError(f"platform {kind!r} is not one of {', '.join(PLATFORMS)}. Choose one with --platform.")
    _alignment_files(alignment_file, files)
    notes = []
    if kind in ("visium", "visium_hd"):
        pos, bin_note = (path, None) if path.is_file() else _positions_file(path, bin_size_um)
        if bin_note:
            notes.append(bin_note)
        if pos is None:
            raise InputError(f"{path}: no Space Ranger tissue positions found. Give the spatial folder, the Space Ranger "
                             "output folder or the tissue_positions file itself.")
        folder = pos.parent
        frame = readers.read_positions(pos)
        notes.append(f"Space Ranger positions {pos.name} read as {frame.attrs['layout']}.")
        if scalefactors_file is not None:
            scalefactors_path = Path(scalefactors_file)
            if not scalefactors_path.is_file():
                raise InputError(f"{scalefactors_path} does not exist. Check the path given with --scalefactors.")
        else:
            scalefactors_path = _beside(folder, _prefix(pos), SCALEFACTORS)
            if scalefactors_path is not None and scalefactors_path.name != "scalefactors_json.json":
                notes.append(f"scale factors {scalefactors_path.name} found beside the positions file by its name.")
        scalefactors = readers.read_scalefactors(scalefactors_path) if scalefactors_path else None
        um_full, how, found = readers.full_resolution_um_per_px(scalefactors, frame)
        notes += [PIXEL_NOTE + n + "." for n in found]
        square = readers.lattice_step(frame) == 1
        if kind == "visium" and (square or (scalefactors or {}).get("bin_size_um")):
            kind = "visium_hd"
        spots = frame[frame["in_tissue"] == 1] if (frame["in_tissue"] == 1).any() else frame
        xy = spots[["pxl_col_in_fullres", "pxl_row_in_fullres"]].to_numpy(float) * um_full
        files.positions = pos
        files.scalefactors = scalefactors_path
        if files.reference_image is None:
            files.reference_image = _beside(folder, _prefix(pos), "tissue_hires_image.png")
            if files.reference_image is None:
                notes.append("no reference image was given and the folder holds no tissue_hires_image.png")
        return Molecular(xy, kind, unit or ("bins" if kind == "visium_hd" else "spots"), pairing or "serial_section",
                         files, notes, layer_um_per_px=um_full, sources=[pos, scalefactors_path],
                         ids=spots["barcode"].astype(str).tolist())
    table = path if path.is_file() else _cell_table(path)
    if table is None:
        raise InputError(f"{path}: no cells table found. Give the Xenium output folder or the cells table itself.")
    frame = readers.read_table(table)
    for names in (("x_centroid", "y_centroid"), ("x", "y"), ("x_um", "y_um")):
        if set(names) <= set(frame.columns):
            xy = frame[list(names)].to_numpy(float)
            break
    else:
        raise InputError(f"{table.name}: needs columns x and y (or x_um and y_um, or x_centroid and y_centroid), found "
                         f"{list(frame.columns)[:8]}. Name the columns of the cell positions in micrometres x and y.")
    unit = unit or "cells"
    fixed, source = None, None
    experiment = _experiment_file(table, path) if kind in ("xenium", "cell_table") and reference_um_per_px is None else None
    if experiment is not None:
        info = readers.read_experiment_xenium(experiment)
        fixed, source = info["pixel_size_um"], "experiment.xenium"
        files.reference_um_per_px = fixed
        notes.append(f"Xenium pixel size {fixed:.5g} um read from {experiment}.")
    if reference_um_per_px is not None:
        fixed, source = float(reference_um_per_px), "declared"
        if kind == "xenium":
            notes.append(f"Xenium pixel size {fixed:.5g} um as given with --reference-um-per-px.")
    ids = next((frame[c].astype(str).tolist() for c in ("cell_id", "id", "barcode") if c in frame.columns), None)
    return Molecular(xy, kind, unit, pairing or ("same_section" if unit == "cells" else "serial_section"), files, notes,
                     fixed_um_per_px=fixed, fixed_source=source, layer_um_per_px=1.0, sources=[table, experiment], ids=ids)


def crop_note(mol: Molecular, image_um: tuple[float, float]) -> str | None:
    if mol.platform not in ("visium", "visium_hd") or not len(mol.xy):
        return None
    reach = mol.xy.max(axis=0)
    if (reach <= np.asarray(image_um) * 1.02).all():
        return None
    return (f"The image is {image_um[0] / 1000:.1f} by {image_um[1] / 1000:.1f} mm and the positions reach {reach[0] / 1000:.1f} "
            f"by {reach[1] / 1000:.1f} mm from the slide's top left corner, so it is smaller than the capture area and probably a "
            "crop of the slide image, and the positions cannot be placed on it without the crop offset, the position of its top "
            "left corner in the full image, which no file here carries.")
