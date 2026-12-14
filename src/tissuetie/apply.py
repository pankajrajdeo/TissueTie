import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import __version__, config
from .project import TIER_LABELS, ProjectError, effective_tier, pair_files, pending_cause, read_project, record_from_doc
from .propose.nucleus_density import FIT, REPORT, in_part
from .transforms import apply_transform, base_matrix, warp_field

COLUMN_SETS = (("x_centroid", "y_centroid", "um", "Xenium cell table"),
               ("x_location", "y_location", "um", "Xenium transcript table"),
               ("pxl_col_in_fullres", "pxl_row_in_fullres", "px", "Space Ranger tissue positions"),
               ("x_um", "y_um", "um", "table with x_um and y_um"),
               ("x", "y", "um", "table with x and y"))
FORWARD_COLUMNS = ("tissue_x_um", "tissue_y_um", "tissue_x_px", "tissue_y_px")
INVERSE_COLUMNS = ("layer_x_um", "layer_y_um")
STATE_COLUMN = "window_state"
STATES = ("measured", "inconclusive", "not_measurable", "outside", "not_listed")
PENDING_FLAG = "--use-pending-section-anyway"


class ApplyError(ValueError):
    pass


def read_table(path: Path) -> pd.DataFrame:
    path = Path(path)
    name = path.name.lower()
    try:
        if name.endswith(".parquet"):
            return pd.read_parquet(path)
        if name.endswith((".tsv", ".tsv.gz", ".txt")):
            return pd.read_csv(path, sep="\t")
        return pd.read_csv(path)
    except (OSError, ValueError) as exc:
        raise ApplyError(f"{path.name}: cannot be read as a table ({exc}). Give a CSV, TSV or parquet file.") from None


def detect_columns(frame: pd.DataFrame, x: str | None, y: str | None) -> tuple[str, str, str | None, str]:
    if x or y:
        if not (x and y):
            raise ApplyError("only one of --x and --y was given. Give both column names.")
        missing = [c for c in (x, y) if c not in frame.columns]
        if missing:
            raise ApplyError(f"the table has no column {missing[0]!r}; its columns are {list(frame.columns)[:10]}. "
                             "Give the names of the x and y columns with --x and --y.")
        return x, y, None, "named columns"
    for cx, cy, unit, label in COLUMN_SETS:
        if cx in frame.columns and cy in frame.columns:
            return cx, cy, unit, label
    raise ApplyError(f"the table has the columns {list(frame.columns)[:10]} and none of the known pairs (x_centroid and "
                     "y_centroid, x_location and y_location, pxl_col_in_fullres and pxl_row_in_fullres, x_um and y_um, "
                     "x and y). Give the names of the x and y columns with --x and --y.")


def inverse_points(rec: dict, q: np.ndarray) -> np.ndarray:
    """Tissue-frame points back to the layer's frame: the inverse of apply_transform, with the warp removed by iteration."""
    post = dict.get(rec, "post")
    if post is not None:
        inv = np.linalg.inv(np.asarray(post, float))
        q = q @ inv[:2, :2].T + inv[:2, 2]
    base = np.linalg.inv(base_matrix(rec))
    qb = q
    warp = dict.get(rec, "warp")
    if warp:
        field = warp_field(warp)
        for _ in range(8):
            qb = q - field(qb)
    return qb @ base[:2, :2].T + base[:2, 2]


def forward_points(rec: dict, xy: np.ndarray) -> np.ndarray:
    return apply_transform(rec, xy)


def _set_of(entry: dict, cx: int, cy: int) -> str:
    if entry.get("set"):
        return entry["set"]
    return "fit" if in_part(cx, cy, FIT) else "report" if in_part(cx, cy, REPORT) else "select"


def _extent_um(folder: Path) -> tuple[float, float] | None:
    folder = Path(folder)
    root, section, layer = folder.parents[2], folder.parent.name, folder.name
    try:
        entry = next(p for p in json.loads((root / "project.json").read_text())["pairs"] if (p["section"], p["layer"]) == (section, layer))
        image = Path(entry["tissue_image"])
        if not image.is_file():
            return None
        from .workflow import image_extent_um

        return image_extent_um(image, float(entry["he_um_per_px"]))
    except (OSError, ValueError, KeyError, StopIteration, ImportError):
        return None


def window_states(folder: Path, tissue_um: np.ndarray, extent_um=None) -> tuple[list[str], dict]:
    """The state of the window each point falls in, from the record's window map: measured, inconclusive or not_measurable;
    outside when the point lies outside the image's frame (past any edge, when the image can be opened) or in a window of a set
    the record lists that holds no entry; and not_listed when the window belongs to a set the record's map does not list at all."""
    try:
        listed = (json.loads(pair_files(folder)[1].read_text()).get("measurement") or {}).get("window_map") or []
    except (OSError, ValueError):
        listed = []
    if not listed:
        return [STATES[4]] * len(tissue_um), {"window_um": None, "sets_listed": [], "windows_listed": 0}
    extent = extent_um if extent_um is not None else _extent_um(folder)
    size = float(listed[0].get("size_um") or 160.0)
    by_window = {(int(w["x"]), int(w["y"])): w["state"] for w in listed}
    sets = sorted({_set_of(w, int(w["x"]), int(w["y"])) for w in listed})
    w = np.floor(tissue_um / size).astype(int)
    out = []
    for (cx, cy), (x, y) in zip(w, tissue_um):
        if x < 0 or y < 0 or (extent is not None and (x >= extent[0] or y >= extent[1])):
            out.append("outside")
        elif (int(cx), int(cy)) in by_window:
            out.append(by_window[(int(cx), int(cy))])
        else:
            out.append("outside" if _set_of({}, int(cx), int(cy)) in sets else "not_listed")
    return out, {"window_um": size, "sets_listed": sets, "windows_listed": len(listed)}


def _entry(project: dict, section: str, layer: str | None) -> dict:
    found = [p for p in project["pairs"] if p["section"] == section and (layer is None or p["layer"] == layer)]
    if not found:
        names = ", ".join(f"{p['section']}/{p['layer']}" for p in project["pairs"]) or "none"
        raise ApplyError(f"the project has no section {section}" + (f" with layer {layer}" if layer else "") +
                         f"; it holds {names}. Give --section (and --layer) as written there.")
    if len(found) > 1:
        raise ApplyError(f"section {section} has {len(found)} layers ({', '.join(p['layer'] for p in found)}). Give --layer.")
    return found[0]


def _pixel_size(entry: dict, inverse: bool, declared: float | None, unit: str, table_unit: str | None) -> float | None:
    if unit == "um":
        return None
    if declared:
        return float(declared)
    if inverse:
        return float(entry["he_um_per_px"])
    if entry.get("layer_um_per_px"):
        return float(entry["layer_um_per_px"])
    if table_unit == "px" and entry.get("platform") in ("visium", "visium_hd"):
        from .inputs import read_molecular

        return read_molecular(entry["molecular"], platform=entry.get("platform_declared")).layer_um_per_px
    raise ApplyError("the table is in pixels and the pixel size of its frame is not known. Give it in micrometres per "
                     "pixel with --um-per-px, or use a table in micrometres.")


def apply_table(root: Path, table: Path, out: Path | None = None, *, section: str, layer: str | None = None,
                inverse: bool = False, x: str | None = None, y: str | None = None, unit: str | None = None,
                um_per_px: float | None = None, allow_pending: bool = False, log=print) -> tuple[Path, Path]:
    """Applies a project section's stored transform to a coordinate table: layer to tissue image, or the reverse with
    INVERSE. Writes the table with new columns and a JSON file beside it that states the frame, unit and y direction."""
    root, table = Path(root), Path(table)
    project = read_project(root)
    entry = _entry(project, section, layer)
    layer = entry["layer"]
    folder = root / "sections" / section / layer
    try:
        doc = json.loads(pair_files(folder)[0].read_text())
    except (OSError, ValueError):
        raise ProjectError(f"{section}/{layer}: the project holds no readable transform.json. Run `tissuetie align` again.") from None
    limits = config.limits(root)
    tier = effective_tier(doc, limits)
    if tier == "pending":
        if not allow_pending:
            raise ApplyError(f"{section}/{layer}: not applied, because {pending_cause(doc, limits)}, so its tier is pending. "
                             f"Correct the alignment in the review app, or pass {PENDING_FLAG} to apply it anyway and "
                             "accept the risk of mis-pairing.")
        log(f"{section}/{layer}: applying a pending transform because {PENDING_FLAG} was given; its points may not sit on "
            "the right tissue.")
    elif tier == "region_level":
        log(f"{section}/{layer}: the tier is region level, so the result places points on the right piece of tissue and "
            "not on the right spot or cell.")
    rec = record_from_doc(doc)
    if rec is None:
        raise ApplyError(f"{section}/{layer}: the stored transform is empty. Run `tissuetie align` again.")
    frame = read_table(table)
    cx, cy, detected_unit, label = detect_columns(frame, x, y)
    in_unit = unit or detected_unit or "um"
    xy = frame[[cx, cy]].to_numpy(float)
    if not np.isfinite(xy).all():
        bad = int((~np.isfinite(xy)).any(axis=1).sum())
        raise ApplyError(f"{table.name}: {bad} rows have no finite {cx} or {cy}. Remove those rows and run again.")
    px_size = _pixel_size(entry, inverse, um_per_px, in_unit, detected_unit)
    um_xy = xy * px_size if in_unit == "px" else xy
    result = frame.copy()
    window_info, states = None, []
    he_um = float(entry["he_um_per_px"])
    if inverse:
        back = inverse_points(rec, um_xy)
        result[INVERSE_COLUMNS[0]], result[INVERSE_COLUMNS[1]] = back[:, 0], back[:, 1]
        added = list(INVERSE_COLUMNS)
        out_frame = "the molecular layer's own frame, micrometres"
    else:
        fwd = forward_points(rec, um_xy)
        result[FORWARD_COLUMNS[0]], result[FORWARD_COLUMNS[1]] = fwd[:, 0], fwd[:, 1]
        result[FORWARD_COLUMNS[2]], result[FORWARD_COLUMNS[3]] = fwd[:, 0] / he_um, fwd[:, 1] / he_um
        added = list(FORWARD_COLUMNS)
        states, window_info = window_states(folder, fwd)
        result[STATE_COLUMN] = states
        added.append(STATE_COLUMN)
        out_frame = ("the tissue image's level 0, origin at its top left corner, x to the right, y downwards; the _um columns are "
                     "micrometres and the _px columns are pixels of level 0 in the pixel-edge convention (pixel i spans i to i+1)")
    exports = root / "exports"
    suffix = ".tsv" if table.name.lower().endswith(".tsv") else ".parquet" if table.suffix.lower() == ".parquet" else ".csv"
    out = Path(out) if out else exports / f"{table.name.split('.')[0]}_{section}_{'to_layer' if inverse else 'to_tissue'}{suffix}"
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.name.lower().endswith(".parquet"):
        result.to_parquet(out, index=False)
    else:
        result.to_csv(out, sep="\t" if out.name.lower().endswith(".tsv") else ",", index=False)
    sidecar = out.with_name(out.name + ".json")
    sidecar.write_text(json.dumps({
        "tissuetie_version": __version__, "section": section, "layer": layer,
        "direction": "tissue image to layer (inverse)" if inverse else "layer to tissue image",
        "input": {"file": table.name, "columns": [cx, cy], "detected_as": label, "unit": in_unit,
                  "um_per_px": px_size, "frame": "the tissue image frame, micrometres" if inverse else
                  "the molecular layer's own frame, as supplied: TissueTie does not flip or rescale it; y is as the source writes it (downwards for Xenium and Space Ranger)"},
        "output": {"columns": added, "frame": out_frame, "y_axis": "down" if not inverse else "as the layer's own"},
        "tissue_um_per_px": he_um, "tier": tier, "measured_tier": doc.get("tier"), "tier_label": TIER_LABELS[tier],
        "residual_um": doc.get("residual_um"), "limits": limits, "transform_source": doc.get("source"),
        "warp": bool(doc.get("warp")), "applied_pending": tier == "pending",
        **({} if inverse or window_info is None else {"window_state": {
            "column": STATE_COLUMN, "values": list(STATES), "counts": {k: states.count(k) for k in STATES if k in states},
            **window_info,
            "meaning": "the state of the measurement window the point falls in: measured (an offset was read there), "
                       "inconclusive (landmarks and no offset), not_measurable (too few landmarks), outside (outside the image's "
                       "frame or in a window of a listed set that holds no entry), not_listed (a window of a set the record's "
                       "window map does not list)"}})}, indent=1))
    return out, sidecar
