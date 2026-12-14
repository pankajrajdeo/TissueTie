import os
import tomllib
from pathlib import Path

from .settings import REGION_LIMIT_UM

SHORTCUTS = {"next": "j", "previous": "k", "accept": "a", "flag": "f", "save": "s", "reset": "r", "propose": "p",
             "flip_x": "x", "flip_y": "y", "rotate_cw": "e", "rotate_ccw": "q", "compare": "c", "points": "v",
             "landmarks": "l", "help": "?"}
COLOURS = ("magenta", "green", "cyan", "yellow", "white", "black")
COMPONENTS = [("elastix", "Non-rigid refinement (ITK-elastix)")]


def _field(key, group, label, description, type_, default, **extra):
    return {"key": key, "group": group, "label": label, "description": description, "type": type_,
            "unit": extra.pop("unit", None), "default": default, **extra}


FIELDS = [
    _field("limits.nucleus_um", "limits", "Cell-accurate limit",
           "The largest error on unseen tissue for a section to count as cell-accurate.", "number", 3, unit="um", min=0.1, max=50),
    _field("limits.tissue_um", "limits", "Tissue-accurate limit",
           "The largest error for a section to count as tissue-accurate.", "number", 28, unit="um", min=1, max=500),
    _field("limits.region_um", "limits", "Region-level limit",
           "The largest error for a section to count as region-level.", "number", REGION_LIMIT_UM, unit="um", min=1, max=2000),
    _field("methods.components", "methods", "Optional components", "Which optional components may be used.", "list", ["elastix"]),
    _field("methods.allow_warp", "methods", "Allow a non-rigid warp",
           "Whether the refinement may return a non-rigid warp. Off keeps every proposed frame affine.", "boolean", True),
    _field("overlay.point_scale", "overlay", "Point size", "How large points are drawn, as a multiple of their true size.",
           "number", 1, min=0.1, max=10),
    _field("overlay.opacity", "overlay", "Point opacity", "How solid the points look over the tissue.", "number", 0.8,
           min=0.1, max=1),
    _field("overlay.colour", "overlay", "Point colour", "The colour of the points.", "choice", "yellow", choices=list(COLOURS)),
    _field("overlay.outline", "overlay", "Point outline", "Whether each point gets a thin light outline.", "boolean", True),
    _field("overlay.compare", "overlay", "How the review opens", "How the review screen opens.", "choice", "overlay",
           choices=["overlay", "checkerboard", "swipe"]),
    _field("overlay.checker_um", "overlay", "Checkerboard square", "The size of one square of the checkerboard.", "number",
           160, unit="um", min=10, max=2000),
    _field("review.nudge_step_um", "review", "Nudge step", "How far one arrow press moves the points.", "choice", 5,
           unit="um", choices=[1, 5, 20, 50]),
    _field("display.length_unit", "display", "Length unit", "Whether lengths are shown in micrometres or millimetres.",
           "choice", "um", choices=["um", "mm"]),
    _field("display.number_format", "display", "Number format", "Whether numbers follow the browser's language or use a plain point.",
           "choice", "locale", choices=["locale", "plain"]),
    _field("display.theme", "display", "Theme", "Light, dark or the system's.", "choice", "system",
           choices=["system", "light", "dark"]),
    _field("display.density", "display", "Density", "Comfortable or compact spacing.", "choice", "comfortable",
           choices=["comfortable", "compact"]),
    _field("export.kinds", "export", "Batch export", "What a batch export writes.", "list", ["transforms", "summary"]),
    _field("export.table_format", "export", "Table format", "Tab or comma separated for the summary table.", "choice", "tsv",
           choices=["tsv", "csv"]),
    _field("export.figure_format", "export", "Figure format", "SVG or PDF for the report figure.", "choice", "svg",
           choices=["svg", "pdf"]),
    *[_field(f"shortcuts.{a}", "shortcuts", a.replace("_", " ").capitalize(), f"The key bound to {a.replace('_', ' ')}.",
             "key", k) for a, k in SHORTCUTS.items()],
]
BY_KEY = {f["key"]: f for f in FIELDS}
DEFAULTS = {f["key"]: f["default"] for f in FIELDS}
FILE_NAME = "tissuetie.toml"


class ConfigError(ValueError):
    def __init__(self, fields: dict):
        super().__init__("; ".join(f"{k}: {v}" for k, v in fields.items()))
        self.fields = fields


def user_config_dir() -> Path:
    return Path(os.environ.get("TISSUETIE_CONFIG_DIR") or Path.home() / ".config" / "tissuetie")


def user_file() -> Path:
    return user_config_dir() / FILE_NAME


def flatten(doc: dict, prefix: str = "") -> dict:
    out = {}
    for k, v in doc.items():
        if isinstance(v, dict):
            out.update(flatten(v, f"{prefix}{k}."))
        else:
            out[f"{prefix}{k}"] = v
    return out


def read_file(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        return {k: v for k, v in flatten(tomllib.loads(path.read_text())).items() if k in BY_KEY}
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def _literal(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(_literal(x) for x in v) + "]"
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'


def write_file(path: Path, values: dict) -> None:
    tables: dict = {}
    for key in sorted(values):
        head, _, leaf = key.rpartition(".")
        tables.setdefault(head, []).append((leaf, values[key]))
    text = ""
    for head, items in tables.items():
        text += f"[{head}]\n" + "".join(f"{k} = {_literal(v)}\n" for k, v in items) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def check(key: str, value):
    f = BY_KEY.get(key)
    if f is None:
        raise ConfigError({key: "this is not a setting"})
    t = f["type"]
    if t in ("number", "integer"):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or (t == "integer" and int(value) != value):
            raise ConfigError({key: "needs a number" if t == "number" else "needs a whole number"})
        if value < f["min"] or value > f["max"]:
            raise ConfigError({key: f"must be between {f['min']} and {f['max']}"})
        return int(value) if t == "integer" else value
    if t == "boolean":
        if not isinstance(value, bool):
            raise ConfigError({key: "needs true or false"})
    elif t == "choice":
        if value not in f["choices"]:
            raise ConfigError({key: f"must be one of {', '.join(str(c) for c in f['choices'])}"})
    elif t == "list":
        if not isinstance(value, list):
            raise ConfigError({key: "needs a list"})
        known = [c for c, _ in COMPONENTS] if key == "methods.components" else None
        if known is not None and any(v not in known for v in value):
            raise ConfigError({key: f"may hold only {', '.join(known)}"})
    elif t == "key":
        if not isinstance(value, str) or len(value) != 1:
            raise ConfigError({key: "needs one key"})
    return value


def values(project: Path | None) -> dict:
    out = dict(DEFAULTS)
    out.update(read_file(user_file()))
    if project is not None:
        out.update(read_file(Path(project) / FILE_NAME))
    return out


def target(project: Path | None) -> Path:
    return Path(project) / FILE_NAME if project is not None else user_file()


def update(project: Path | None, changes: dict) -> None:
    errors = {}
    checked = {}
    for k, v in changes.items():
        try:
            checked[k] = check(k, v)
        except ConfigError as exc:
            errors.update(exc.fields)
    if errors:
        raise ConfigError(errors)
    stored = read_file(target(project))
    stored.update(checked)
    write_file(target(project), stored)


def reset(project: Path | None, keys: list | None) -> None:
    stored = read_file(target(project))
    stored = {} if keys is None else {k: v for k, v in stored.items() if k not in keys}
    path = target(project)
    if stored:
        write_file(path, stored)
    elif path.is_file():
        path.unlink()


def limits(project: Path | None) -> dict:
    v = values(project)
    return {"nucleus_um": v["limits.nucleus_um"], "tissue_um": v["limits.tissue_um"], "region_um": v["limits.region_um"]}
