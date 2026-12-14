"""The one way to apply a stored layer-to-image transform to points.

An affine record has a 3x3 `matrix` (layer µm -> image µm). A warped record has no usable `matrix`: it has a
`base_matrix`, a smooth `warp` (a thin-plate spline displacement field fitted in the image frame the base matrix
produces) and optionally a `post` 3x3 applied last. Reading `matrix` from a warped record raises, so a caller that
does not go through `apply_transform` fails loudly instead of drawing an affine approximation as if it were the
transform. A bare matrix (array or nested list) is accepted as an affine record.
"""
import base64
import json
from functools import lru_cache

import numpy as np

WARP_KINDS = ("thin_plate_spline",)
NEIGHBOURS = 6
CAP_SLACK_UM = 1.0


class WarpNeedsApply(KeyError):
    pass


class WarpedRecord(dict):
    """A stored transform record with a warp: `matrix` cannot be read from it."""

    def _refuse(self):
        raise WarpNeedsApply("this section's transform is a warp, not a matrix; map points with "
                             "tissuetie.apply_transform(record, xy)")

    def __getitem__(self, key):
        if key == "matrix":
            self._refuse()
        return super().__getitem__(key)

    def get(self, key, default=None):
        if key == "matrix":
            self._refuse()
        return super().get(key, default)


def guard(record):
    return WarpedRecord(record) if isinstance(record, dict) and dict.get(record, "warp") else record


def has_transform(record) -> bool:
    return isinstance(record, dict) and bool(dict.get(record, "matrix") or dict.get(record, "warp"))


def _m(value) -> np.ndarray:
    m = np.asarray(value, float)
    if m.shape == (2, 3):
        m = np.vstack([m, [0, 0, 1]])
    if m.shape != (3, 3):
        raise ValueError(f"a transform matrix is 3x3 (or 2x3), got {m.shape}")
    return m


def _affine(m: np.ndarray, xy: np.ndarray) -> np.ndarray:
    return xy @ m[:2, :2].T + m[:2, 2]


def support_mask(support: dict | None) -> tuple[np.ndarray, float] | None:
    """The warp's support (where the tissue is, image frame) as a boolean grid and its µm per cell."""
    if not support:
        return None
    h, w = support["shape"]
    bits = np.unpackbits(np.frombuffer(base64.b64decode(support["bits"]), np.uint8))[:h * w]
    return bits.reshape(h, w).astype(bool), float(support["um_per_px"])


def pack_support(mask: np.ndarray, um_per_px: float) -> dict:
    return {"um_per_px": um_per_px, "shape": list(mask.shape),
            "bits": base64.b64encode(np.packbits(mask.astype(bool).ravel()).tobytes()).decode()}


class _Field:
    """A warp's displacement: the spline inside the controls' hull and on the support (the tissue), capped at the
    largest displacement among the nearest controls (plus CAP_SLACK_UM); outside the hull or off the support, where
    no window constrains it, the displacement at the nearest control. With DECAY_UM the displacement is scaled by 1
    up to half that distance from the nearest control and falls linearly to zero at DECAY_UM, so far from every
    measured window the transform is the one the warp refines."""

    def __init__(self, controls: np.ndarray, shifts: np.ndarray, smoothing: float, support=None, decay_um: float = 0.0):
        from scipy.interpolate import RBFInterpolator
        from scipy.spatial import Delaunay, cKDTree

        self.rbf = RBFInterpolator(controls, shifts, kernel="thin_plate_spline", smoothing=smoothing)
        self.tree = cKDTree(controls)
        self.hull = Delaunay(controls)
        self.at_controls = self.rbf(controls)
        k = min(NEIGHBOURS + 1, len(controls))
        _, idx = self.tree.query(controls, k=k)
        mags = np.hypot(*shifts.T)
        self.cap = mags[idx].max(axis=1) + CAP_SLACK_UM
        self.support = support
        self.decay_um = decay_um

    def __call__(self, q: np.ndarray) -> np.ndarray:
        if len(q) == 0:
            return np.zeros((0, 2))
        dist, near = self.tree.query(q)
        d = self.at_controls[near].copy()
        inside = self.hull.find_simplex(q) >= 0
        if self.support is not None:
            grid, um = self.support
            r, c = np.floor(q[:, 1] / um).astype(int), np.floor(q[:, 0] / um).astype(int)
            ok = (r >= 0) & (r < grid.shape[0]) & (c >= 0) & (c < grid.shape[1])
            on = np.zeros(len(q), bool)
            on[ok] = grid[r[ok], c[ok]]
            inside &= on
        if inside.any():
            d[inside] = self.rbf(q[inside])
            mag = np.hypot(*d[inside].T)
            cap = self.cap[near[inside]]
            over = mag > cap
            if over.any():
                d[np.flatnonzero(inside)[over]] *= (cap[over] / mag[over])[:, None]
        if self.decay_um > 0:
            d *= np.clip(2.0 - 2.0 * dist / self.decay_um, 0.0, 1.0)[:, None]
        return d


@lru_cache(maxsize=64)
def _field(controls: bytes, shifts: bytes, n: int, smoothing: float, support: str | None, decay_um: float) -> _Field:
    c = np.frombuffer(controls, float).reshape(n, 2)
    d = np.frombuffer(shifts, float).reshape(n, 2)
    return _Field(c, d, smoothing, support_mask(json.loads(support)) if support else None, decay_um)


def warp_field(warp: dict) -> _Field:
    if warp.get("kind") not in WARP_KINDS:
        raise ValueError(f"warp kind {warp.get('kind')!r} is not one of {WARP_KINDS}")
    c = np.ascontiguousarray(warp["controls"], float).reshape(-1, 2)
    d = np.ascontiguousarray(warp["shifts"], float).reshape(-1, 2)
    if len(c) != len(d) or len(c) < 3:
        raise ValueError("a warp needs as many shifts as controls, and at least 3")
    if not (np.isfinite(c).all() and np.isfinite(d).all()):
        raise ValueError("a warp's controls and shifts must be finite")
    if np.linalg.matrix_rank(np.c_[c, np.ones(len(c))]) < 3 or len(np.unique(c, axis=0)) < len(c):
        raise ValueError("a warp's controls must be distinct and not all on one line")
    support = json.dumps(warp["support"], sort_keys=True) if warp.get("support") else None
    decay = float(warp.get("decay_um") or 0.0)
    if not np.isfinite(decay) or decay < 0:
        raise ValueError("a warp's decay distance must be finite and not negative")
    return _field(c.tobytes(), d.tobytes(), len(c), float(warp.get("smoothing", 0.0)), support, decay)


def base_matrix(record) -> np.ndarray:
    """The affine part a record starts with (its matrix, or a warp's base matrix)."""
    return _base(record) if isinstance(record, dict) else _m(record)


def _base(record: dict) -> np.ndarray:
    if dict.get(record, "warp") and dict.get(record, "base_matrix") is not None:
        return _m(dict.get(record, "base_matrix"))
    return _m(dict.get(record, "matrix"))


def apply_transform(record, xy) -> np.ndarray:
    """XY (layer µm, N x 2) in the image frame under RECORD (a stored transform record, or a bare matrix)."""
    xy = np.asarray(xy, float).reshape(-1, 2)
    if not isinstance(record, dict):
        return _affine(_m(record), xy)
    out = _affine(_base(record), xy)
    warp = dict.get(record, "warp")
    if warp and len(out):
        out = out + warp_field(warp)(out)
    post = dict.get(record, "post")
    if post is not None:
        out = _affine(_m(post), out)
    return out


def record_of(record) -> dict:
    """The transform part of a record, as plain lists: {matrix} or {base_matrix, warp[, post]}."""
    if not isinstance(record, dict):
        return {"matrix": _m(record).round(6).tolist()}
    if dict.get(record, "warp"):
        out = {"base_matrix": _base(record).round(6).tolist(), "warp": dict.get(record, "warp")}
        if dict.get(record, "post") is not None:
            out["post"] = _m(dict.get(record, "post")).round(6).tolist()
        return out
    return {"matrix": _base(record).round(6).tolist()}
