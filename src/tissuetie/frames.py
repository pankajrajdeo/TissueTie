"""A layer's per-section frames file: how layer µm map to image µm, section by section.

Every key is declared and an unknown key is refused. An entry gives either a full affine (`matrix`, or 3+ `landmarks`
pairs fitted by least squares) or simple parameters applied in this order: axes swapped, one axis mirrored, rotated
about the origin, scaled, then the offset subtracted (image µm = scale * R * F * layer µm - d), which is the frame
convention px = (µm - d) / µm_per_px of tools that crop a slide-level frame. A `warp` (a thin-plate spline
displacement field in the image frame) may follow, and a `post` matrix last. Whatever an entry says, it is
measured before it is used.
"""
from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

import numpy as np
import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from . import files
from .transforms import base_matrix, record_of, support_mask, warp_field

Matrix = List[List[float]]
Landmark = Tuple[float, float, float, float]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _finite(name: str, value) -> None:
    if value is not None and not np.isfinite(np.asarray(value, float)).all():
        raise ValueError(f"{name} must be finite numbers")


def _invertible(name: str, m) -> None:
    if m is None:
        return
    _finite(name, m)
    if abs(np.linalg.det(as_3x3(m)[:2, :2])) < 1e-9:
        raise ValueError(f"{name} is singular")


class Correction(_Strict):
    """An operator's change to one section's current frame. A nudge, mirror, quarter turn or scale applies on top of
    the current frame about the section's centre in the image; landmarks (layer x, y, image x, y) or a matrix replace
    it."""
    nudge_um: Optional[Tuple[float, float]] = None
    flip: Optional[Literal["x", "y"]] = None
    rotate_deg: Literal[0, 90, 180, 270] = 0
    scale: float = 1.0
    landmarks: Optional[List[Landmark]] = None
    matrix: Optional[Matrix] = None

    @model_validator(mode="after")
    def _one_kind(self) -> "Correction":
        _finite("nudge_um", self.nudge_um)
        _finite("scale", self.scale)
        _finite("landmarks", self.landmarks)
        _invertible("matrix", self.matrix)
        local = self.nudge_um is not None or self.flip or self.rotate_deg or self.scale != 1.0
        if (self.landmarks is not None) + (self.matrix is not None) + bool(local) > 1:
            raise ValueError("a correction is a nudge/flip/rotation/scale, landmarks, or a matrix: one of them")
        if self.landmarks is not None and len(self.landmarks) < 3:
            raise ValueError("landmarks: at least 3 pairs are needed for an affine")
        if self.scale <= 0:
            raise ValueError("scale must be positive")
        return self


class Warp(_Strict):
    kind: Literal["thin_plate_spline"] = "thin_plate_spline"
    controls: List[Tuple[float, float]]
    shifts: List[Tuple[float, float]]
    smoothing: float = 0.0
    decay_um: Optional[float] = None
    support: Optional[Dict[str, Any]] = None
    fitted: Dict[str, Any] = {}

    @model_validator(mode="after")
    def _field(self) -> "Warp":
        _finite("smoothing", self.smoothing)
        if self.smoothing < 0:
            raise ValueError("smoothing must not be negative")
        if self.support is not None:
            try:
                grid, um = support_mask(self.support)
            except (KeyError, ValueError, TypeError) as exc:
                raise ValueError(f"support: {exc}") from None
            if not (np.isfinite(um) and um > 0 and grid.size == np.prod(self.support["shape"])):
                raise ValueError("support: a positive µm per cell and a grid of the stated shape")
        warp_field(self.model_dump())
        return self


class Frame(_Strict):
    dx_um: float = 0.0
    dy_um: float = 0.0
    scale: float = 1.0
    rotate_deg: float = 0.0
    flip: Literal["none", "x", "y"] = "none"
    swap_axes: bool = False
    matrix: Optional[Matrix] = None
    landmarks: Optional[List[Landmark]] = None
    warp: Optional[Warp] = None
    post: Optional[Matrix] = None
    source: Literal["supplied", "manual", "fit"] = "supplied"
    by: Optional[str] = None
    at: Optional[str] = None
    note: str = ""
    correction: Optional[Correction] = None
    replaces: Optional[Dict[str, Any]] = None
    diagnostics: Dict[str, Any] = {}

    @model_validator(mode="after")
    def _one_kind(self) -> "Frame":
        simple = (self.dx_um, self.dy_um, self.scale, self.rotate_deg, self.flip, self.swap_axes) != \
            (0.0, 0.0, 1.0, 0.0, "none", False)
        if (self.matrix is not None) + (self.landmarks is not None) + simple > 1:
            raise ValueError("a frame gives a matrix, landmarks, or offset/scale/rotation/flip parameters: one of them")
        if self.landmarks is not None and len(self.landmarks) < 3:
            raise ValueError("landmarks: at least 3 pairs are needed for an affine")
        for name in ("dx_um", "dy_um", "scale", "rotate_deg", "landmarks"):
            _finite(name, getattr(self, name))
        if self.scale <= 0:
            raise ValueError("scale must be positive")
        _invertible("matrix", self.matrix)
        _invertible("post", self.post)
        if self.source == "manual" and not (self.by and self.at):
            raise ValueError("a manual frame records who made it (by) and when (at)")
        return self

    def to_matrix(self) -> np.ndarray:
        if self.matrix is not None:
            return as_3x3(self.matrix)
        if self.landmarks is not None:
            return from_landmarks(self.landmarks)
        f = np.eye(2)
        if self.swap_axes:
            f = f[::-1]
        if self.flip != "none":
            f = np.diag([-1.0, 1.0] if self.flip == "x" else [1.0, -1.0]) @ f
        t = np.deg2rad(self.rotate_deg)
        r = np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]])
        m = np.eye(3)
        m[:2, :2] = self.scale * r @ f
        m[:2, 2] = [-self.dx_um, -self.dy_um]
        return m

    def to_record(self) -> dict:
        if self.warp is None:
            out = {"matrix": self.to_matrix().tolist()}
        else:
            out = {"base_matrix": self.to_matrix().tolist(),
                   "warp": self.warp.model_dump(exclude_defaults=True) | {"kind": self.warp.kind}}
        if self.post is not None:
            out["post"] = as_3x3(self.post).tolist()
        return out

    @classmethod
    def from_record(cls, record: dict, **fields) -> "Frame":
        r = record_of(record)
        return cls(matrix=base_matrix(r).tolist(), warp=r.get("warp"), post=r.get("post"), **fields)


class FramesFile(_Strict):
    units: Literal["um"] = "um"
    provenance: str = ""
    frames: Dict[str, Frame] = {}


def as_3x3(m) -> np.ndarray:
    m = np.asarray(m, float)
    if m.shape == (2, 3):
        m = np.vstack([m, [0, 0, 1]])
    if m.shape != (3, 3) or not np.allclose(m[2], [0, 0, 1]):
        raise ValueError(f"a transform matrix is 3x3 (or 2x3) with last row 0 0 1, got {m.tolist()}")
    return m


def from_landmarks(pairs) -> np.ndarray:
    """Least-squares affine taking layer (x, y) to image (x, y) from rows (layer x, layer y, image x, image y)."""
    p = np.asarray(pairs, float)
    a = np.c_[p[:, :2], np.ones(len(p))]
    if np.linalg.matrix_rank(a) < 3:
        raise ValueError("landmarks are collinear; an affine needs three not on one line")
    coef, *_ = np.linalg.lstsq(a, p[:, 2:], rcond=None)
    return np.vstack([coef.T, [0, 0, 1]])


def landmark_error(pairs, matrix: np.ndarray) -> float:
    p = np.asarray(pairs, float)
    fit = p[:, :2] @ matrix[:2, :2].T + matrix[:2, 2]
    return float(np.max(np.hypot(*(fit - p[:, 2:]).T)))


def about(centre, linear: np.ndarray) -> np.ndarray:
    """The 3x3 transform applying LINEAR (2x2) about CENTRE."""
    c = np.asarray(centre, float)
    m = np.eye(3)
    m[:2, :2] = linear
    m[:2, 2] = c - linear @ c
    return m


def corrected(current: dict, correction: Correction, centre) -> dict:
    """The transform record CORRECTION gives when applied to the record CURRENT (layer µm -> image µm), CENTRE in
    image µm. Landmarks or a matrix replace it; anything else applies after it (after its warp, if it has one)."""
    if correction.matrix is not None:
        return {"matrix": as_3x3(correction.matrix).tolist()}
    if correction.landmarks is not None:
        return {"matrix": from_landmarks(correction.landmarks).tolist()}
    lin = np.eye(2)
    if correction.flip:
        lin = np.diag([-1.0, 1.0] if correction.flip == "x" else [1.0, -1.0])
    k = correction.rotate_deg // 90
    rot = np.linalg.matrix_power(np.array([[0.0, -1.0], [1.0, 0.0]]), k)
    m = about(centre, correction.scale * rot @ lin)
    if correction.nudge_um is not None:
        m[:2, 2] += correction.nudge_um
    return compose(m, current)


def compose(m: np.ndarray, record: dict) -> dict:
    """The record that applies RECORD, then the 3x3 M."""
    r = record_of(record)
    if r.get("warp"):
        return {**r, "post": (m @ as_3x3(r.get("post", np.eye(3)))).tolist()}
    return {"matrix": (m @ base_matrix(r)).tolist()}


def record_from_doc(doc: dict) -> dict | None:
    """The transform record a stored transform document holds: its matrix (or base matrix), its warp and its post
    matrix, applied in that order. A document with only a matrix, or a matrix and a warp, reads as it always did."""
    matrix = doc.get("matrix")
    if matrix is None:
        matrix = doc.get("base_matrix")
    if matrix is None or not len(matrix):
        return None
    base, post, warp = as_3x3(matrix), doc.get("post"), doc.get("warp")
    if warp:
        out = {"base_matrix": base.tolist(), "warp": warp}
        if post is not None:
            out["post"] = as_3x3(post).tolist()
        return out
    return {"matrix": (base if post is None else as_3x3(post) @ base).tolist()}


def doc_fields(record) -> dict:
    """The fields of a stored transform document for RECORD: `matrix` (two rows; the base matrix of a warped record),
    and for a warped record `warp` and, when it has one, `post` (two rows). Reading them back with `record_from_doc`
    gives a record that places every point where RECORD does."""
    base = base_matrix(record)
    post = dict.get(record, "post") if isinstance(record, dict) else None
    warp = dict.get(record, "warp") if isinstance(record, dict) else None
    if not warp:
        return {"matrix": (base if post is None else as_3x3(post) @ base)[:2].tolist()}
    out = {"matrix": base[:2].tolist(), "warp": warp}
    if post is not None:
        out["post"] = as_3x3(post)[:2].tolist()
    return out


class _UniqueKeys(yaml.SafeLoader):
    pass


def _mapping(loader, node, deep=False):
    keys = [loader.construct_object(k, deep=deep) for k, _ in node.value]
    repeated = sorted({str(k) for k in keys if keys.count(k) > 1})
    if repeated:
        raise yaml.constructor.ConstructorError(None, None, f"duplicate keys {repeated}", node.start_mark)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)


_UniqueKeys.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def _no_duplicates(pairs):
    keys = [k for k, _ in pairs]
    repeated = sorted({k for k in keys if keys.count(k) > 1})
    if repeated:
        raise ValueError(f"duplicate keys {repeated}")
    return dict(pairs)


def load(path: Path) -> FramesFile:
    path = Path(path)
    try:
        raw = yaml.load(path.read_text(), Loader=_UniqueKeys) if path.suffix in (".yaml", ".yml") else \
            json.loads(path.read_text(), object_pairs_hook=_no_duplicates)
    except yaml.YAMLError as exc:
        raise ValueError(f"{path}: {exc}") from None
    if isinstance(raw, dict) and "matrix" in raw:
        raw = {"frames": {"*": raw}}
    try:
        return FramesFile.model_validate(raw or {})
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from None


def save_entry(path: Path, section: str, frame: Frame) -> FramesFile:
    """Writes FRAME for SECTION into the frames file at PATH (created when absent), atomically and under a lock;
    every other entry is kept as it was."""
    path = Path(path)
    with files.locked(path):
        doc = load(path) if path.exists() else FramesFile()
        doc.frames[section] = frame
        doc = FramesFile.model_validate(doc.model_dump())
        body = {"units": doc.units, **doc.model_dump(exclude_defaults=True, mode="json")}
        text = json.dumps(body, indent=1) + "\n" if path.suffix == ".json" else \
            yaml.safe_dump(body, sort_keys=False, default_flow_style=None, width=120)
        with files.staged(path) as tmp:
            tmp.write_text(text)
    return doc


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
