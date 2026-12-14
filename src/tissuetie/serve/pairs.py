import datetime
import hashlib
import json
import os
import re
import threading
from collections import OrderedDict
from pathlib import Path

import cv2
import imagecodecs
import numpy as np

from .. import advice, audit as audit_module, config, frames, keypoints as kp, offsets
from ..inputs import InputError, read_molecular
from ..project import (PROJECT_FILE, commit_revision, effective_tier, measurement_document, pair_files, read_project,
                       record_from_doc, transform_document)
from ..propose import entry as propose_entry
from ..propose import nucleus_layer, readers
from ..propose import supplied as supplied_inputs
from ..propose.nucleus_density import REPORT
from ..pyramid import SERVE_TILE, open_plain, open_pyramid, tile_jpeg
from ..settings import Settings
from ..tissue import POROUS, find_tissue
from ..transforms import apply_transform, base_matrix, has_transform, record_of, warp_field
from .errors import Conflict, Invalid, NotDisplayable, NotFound, Refused

THUMB_SIDE = 320
MAX_POINTS = 200_000
SPOT_DIAMETER_UM = 55
PROPOSER_LABELS = {"supplied": "Supplied files", "image_features": "Matched image features",
                   "footprint": "Tissue outline", "nucleus_density": "Nucleus density", "elastic": "Non-rigid refinement",
                   "manual": "Corrected by hand"}
UNITS = {"spots": "spot", "cells": "cell", "bins": "bin"}
KEPT = 6


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "project"


def project_id(root: Path) -> str:
    root = Path(root).resolve()
    return f"{slug(root.name)}-{hashlib.sha1(str(root).encode()).hexdigest()[:6]}"


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text()) if path.is_file() else None
    except (OSError, ValueError):
        return None


def write_json(path: Path, doc: dict) -> None:
    from ..files import staged

    with staged(path) as tmp:
        tmp.write_text(json.dumps(doc, indent=1, default=str))


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


user_name = audit_module.user_name


INFORMATION_ONLY = {"pending", "region_level"}


def reason_codes(doc: dict) -> set:
    return {r.get("code") for r in doc.get("reasons") or []}


def is_proposed_unverified(doc: dict) -> bool:
    return "proposed_unverified" in reason_codes(doc)


def api_tier(doc: dict, limits: dict) -> str:
    if is_proposed_unverified(doc):
        return "pending"
    return effective_tier(doc, limits)


def needs_person(status: str, tier: str, doc: dict) -> bool:
    if status == "flagged":
        return True
    if status != "needs_review":
        return False
    if tier in ("pending", "region_level"):
        return True
    return bool(reason_codes(doc) - INFORMATION_ONLY)


class Pair:
    def __init__(self, root: Path, entry: dict):
        self.root = Path(root)
        self.entry = entry
        self.section, self.layer = entry["section"], entry["layer"]
        self.folder = self.root / "sections" / self.section / self.layer
        self.lock = threading.RLock()
        self._pyr = self._mask = self._mol = self._nuclei = None

    @property
    def doc(self) -> dict:
        d = read_json(pair_files(self.folder)[0])
        if d is None:
            raise NotFound(f"{self.section} has no alignment record for layer {self.layer}.")
        return d

    @property
    def measurement(self) -> dict:
        return read_json(pair_files(self.folder)[1]) or {}

    @property
    def decision(self) -> dict | None:
        return read_json(self.folder / "decision.json")

    def limits(self) -> dict:
        return config.limits(self.root)

    def settings(self) -> Settings:
        lim = self.limits()
        return Settings(nucleus_residual_um=lim["nucleus_um"], tissue_residual_um=lim["tissue_um"])

    def display(self) -> bool:
        return bool(read_project(self.root).get("display_images", True))

    def pyramid(self):
        with self.lock:
            if self._pyr is None:
                path = Path(self.entry["tissue_image"])
                if not path.is_file():
                    raise NotFound(f"The tissue image {path.name} is no longer where it was.")
                try:
                    self._pyr = open_pyramid(path)
                except Exception:
                    try:
                        self._pyr = open_plain(path, self.entry.get("tissue_um_per_px_declared") or self.entry["he_um_per_px"])
                    except (OSError, ValueError) as exc:
                        raise NotFound(str(exc)) from None
            return self._pyr

    def mask(self):
        with self.lock:
            if self._mask is None:
                self._mask = find_tissue(self.pyramid(), POROUS)
            return self._mask

    def molecular(self):
        with self.lock:
            if self._mol is None:
                e = self.entry
                self._mol = read_molecular(e["molecular"], platform=e.get("platform_declared"),
                                           reference_image=e.get("reference_image"),
                                           reference_um_per_px=e.get("reference_um_per_px_declared"),
                                           reference_kind=e.get("reference_kind"), alignment_file=e.get("alignment_file"),
                                           unit=e.get("unit_declared"), pairing=e.get("pairing_declared"),
                                           table_name=e.get("table_declared"), scalefactors_file=e.get("scalefactors_file"),
                                           coordinate_um_per_px=e.get("coordinate_um_per_px_declared"),
                                           bin_size_um=e.get("bin_size_declared"))
            return self._mol

    def nuclei(self):
        with self.lock:
            if self._nuclei is None:
                mol = self.molecular()
                found = nucleus_layer.read_beside(mol.sources, len(mol.xy)) if mol.platform == "xenium" else (None, None)
                self._nuclei = (found[0],)
            return self._nuclei[0]

    def supplied(self):
        with self.lock:
            return supplied_inputs.load(self.molecular().files, self.pyramid().um_per_px)

    def close(self) -> None:
        with self.lock:
            if self._pyr is not None:
                self._pyr.close()
                self._pyr = None


class Cache:
    def __init__(self, size: int = 6):
        self.size = size
        self.items: OrderedDict = OrderedDict()
        self.lock = threading.Lock()

    def get(self, root: Path, section: str, layer: str) -> Pair:
        key = (str(Path(root).resolve()), section, layer)
        with self.lock:
            if key in self.items:
                self.items.move_to_end(key)
                return self.items[key]
        project = read_project(root)
        entry = next((p for p in project["pairs"] if (p["section"], p["layer"]) == (section, layer)), None)
        if entry is None:
            raise NotFound(f"The project has no section {section} with layer {layer}.")
        pair = Pair(root, entry)
        with self.lock:
            self.items[key] = pair
            while len(self.items) > self.size:
                self.items.popitem(last=False)[1].close()
        return pair

    def forget(self, root: Path) -> None:
        key = str(Path(root).resolve())
        with self.lock:
            for k in [k for k in self.items if k[0] == key]:
                self.items.pop(k).close()


def status_of(doc: dict, decision: dict | None) -> str:
    if decision and decision.get("decision") in ("accepted", "flagged"):
        return decision["decision"]
    return doc["status"]


def row(pair: Pair, project: dict, display: bool, base: str) -> dict:
    d = pair.doc
    e = pair.entry
    lim = pair.limits()
    dec = pair.decision
    proposer = d.get("proposer")
    return {"section": pair.section, "layer": pair.layer, "subject": e.get("subject"), "group": e.get("group"),
            "unit": d["unit"], "platform": e["platform"], "n_points": e["n_points"], "tier": api_tier(d, lim),
            "residual_um": d["residual_um"], "fitted_um": d.get("fitted_um"), "proposer": proposer,
            "proposer_label": PROPOSER_LABELS.get(proposer.split(">")[-1] if proposer else "", proposer),
            "source": d["source"], "kind": "warp" if d.get("warp") else "affine", "status": status_of(d, dec),
            "reasons": d.get("reasons", []), "reason": d.get("reason"),
            "next_steps": advice.next_steps(advice.merged(pair.root, d, pair.measurement)),
            "proposed_unverified": is_proposed_unverified(d),
            "thumbnail": f"{base}/sections/{pair.section}/{pair.layer}/thumbnail.jpg" if display else None,
            "changed_at": (d.get("saved") or {}).get("at") or d.get("measured_at"),
            "has_residual_map": bool(d.get("has_residual_map"))}


def matrix_of(d: dict):
    if d.get("warp"):
        return d["matrix"]
    return d["matrix"]


record_from = record_from_doc


def layer_xy(pair: Pair) -> np.ndarray:
    return pair.molecular().xy


def centre_um(pair: Pair, rec: dict | None) -> list:
    xy = layer_xy(pair)
    if rec is None or not len(xy):
        return [0.0, 0.0]
    return np.median(apply_transform(rec, xy), axis=0).tolist()


def window_map_of(m: dict) -> list | None:
    return ((m.get("measurement") or {}).get("window_map")) or None


def residual_map(pair: Pair) -> dict:
    wm = window_map_of(pair.measurement)
    if not wm:
        raise NotFound("This section has no per-window error map.")
    pyr = pair.pyramid()
    return {"window_um": wm[0]["size_um"], "min_points": offsets.MIN_WINDOW_POINTS,
            "extent_um": [pyr.width * pyr.um_per_px, pyr.height * pyr.um_per_px],
            "windows": [{"x": w["x"], "y": w["y"], "n": w["n_points"],
                         "state": w["state"], "offset_um": w["offset_um"],
                         "resolved_by_neighbours": bool(w.get("resolved_by_neighbours")), "reason": w.get("reason"),
                         "pool": w.get("pool"),
                         "length_um": w["length_um"], "passed_nucleus_level": w["passed_nucleus_level"],
                         "passed_tissue_level": w["passed_tissue_level"], "report": w["report"], "set": w.get("set"),
                         "size_um": w["size_um"]} for w in wm]}


def orientation_of(rec: dict, m: dict) -> dict:
    lin = np.asarray(base_matrix(rec), float)[:2, :2]
    mirrored = bool(np.linalg.det(lin) < 0)
    r = lin @ np.diag([-1.0, 1.0]) if mirrored else lin
    turn = int(round(np.degrees(np.arctan2(r[1, 0], r[0, 0])) / 90.0)) % 4 * 90
    evidence = (m.get("proposer_evidence") or {}).get("image_features")
    amb = (evidence or {}).get("orientation_ambiguity") or (m.get("search") or {}).get("orientation_ambiguity") or {}
    second = amb.get("ratio_second_to_best")
    scores = sorted((c["coarse_iou"] for c in (m.get("search") or {}).get("coarse") or [] if c.get("coarse_iou") is not None),
                    reverse=True)
    best, second_best = (scores[0], scores[1]) if len(scores) >= 2 and not evidence else (None, None)
    return {"rotation_deg": turn, "mirrored": mirrored,
            "basis": "inliers of image-feature matches of the reference to the H&E" if evidence
            else "overlap of the layer's footprint with the tissue outline",
            "best": best, "second_best": second_best, "second_best_orientation": None,
            "ratio": round(1.0 / second, 3) if second else None, "ambiguous": None if not amb else bool((amb.get("tied") or 0) >= 2)}


def quality(pair: Pair, rec: dict | None, m: dict, d: dict) -> dict | None:
    me = m.get("measurement")
    if rec is None or not me:
        return None
    frame = me.get("implied_frame") or kp.scale_verdict(kp.implied_frame(rec))
    declared = pair.entry.get("tissue_um_per_px_declared") or pair.entry.get("he_um_per_px")
    scatter = me.get("scatter")
    reg = me.get("registration_error_um") or {}
    unit = d["unit"]
    stats = None
    if scatter:
        stats = {"per_point": {"noun": "nucleus" if unit == "cell" else unit, "median_um": scatter.get("median_um"),
                               "p90_um": scatter.get("p90_um"), "n": (m.get("nucleus") or m.get("cells") or {}).get("n_landmarks") or 0,
                               "includes": scatter.get("includes")},
                 "systematic_offset": None}
        cmp_ = me.get("comparison")
        if cmp_ and cmp_.get("median_um") is not None:
            stats["systematic_offset"] = {"median_um": cmp_["median_um"], "window_um": cmp_["square_um"],
                                          "n_windows": cmp_["n_squares"]}
    passed = me.get("passed_share")
    if isinstance(passed, (int, float)):
        passed = {"nucleus_level": None, "tissue_level": passed}
    needs = me.get("needs")
    return {"orientation": orientation_of(rec, m),
            "pixel_size": None if declared is None else {
                "declared_um_per_px": declared, "implied_um_per_px": round(float(declared) * frame["scale"], 5),
                "implied_by": "the scale the registration implies between the layer and the image",
                "flag": bool(frame.get("flag")), "refused": bool(frame.get("refused"))},
            "error_stats": stats,
            "route": me.get("route"), "covered_share": me.get("covered_share"), "passed_share": passed,
            "inconclusive_share": me.get("inconclusive_share"), "largest_unread_share": me.get("largest_unread_share"),
            "n_windows": me.get("n_windows"), "n_measurable": me.get("n_measurable"), "n_measured": me.get("n_measured"),
            "n_inconclusive": me.get("n_inconclusive"),
            "needs": None if not needs else {"covered_share": needs.get("covered_share"), "passed_share": needs.get("passed_share"),
                                             "largest_unread_share_max": needs.get("largest_unread_share_max")},
            "cautions": list(me.get("cautions") or []),
            "registration_error": {"median_um": reg.get("median"), "p90_um": reg.get("p90"),
                                   "p90_interval_um": reg.get("p90_interval"), "median_interval_um": reg.get("median_interval")},
            "cross_check": me.get("cross_check"), "reason": me.get("reason"), "verified": me.get("verified"),
            "not_verified": me.get("not_verified")}


def detail(pair: Pair, project: dict, base: str) -> dict:
    d, m, e = pair.doc, pair.measurement, pair.entry
    lim = pair.limits()
    display = pair.display()
    rec = record_from(d)
    kept = (m.get("keypoints") or {}).get("kept") or {}
    res = m.get("nucleus") if (m.get("nucleus") or {}).get("measured") else m.get("cells") \
        if (m.get("cells") or {}).get("measured") else None
    residual = {"unseen_um": d["residual_um"], "fitted_um": d.get("fitted_um"),
                "n_unseen": kept.get("n_unseen") or m.get("n_landmarks") or 0, "n_fitted": kept.get("n_fit") or 0,
                "windows_unseen": kept.get("n_windows") or (res or {}).get("n_windows") or 0,
                "null_um": None, "basis": d.get("measurement_kind") or "tissue outline"}
    pyr = None
    image = None
    try:
        pyr = pair.pyramid()
        image = {"width": pyr.width, "height": pyr.height, "um_per_px": pyr.um_per_px, "tile_size": SERVE_TILE,
                 "levels": pyr.n_levels, "tiles": f"{base}/sections/{pair.section}/{pair.layer}/tiles/tissue/{{z}}/{{x}}/{{y}}.jpg",
                 "displayable": display}
    except NotFound:
        image = None
    start = m.get("start")
    unit = d["unit"]
    sec = f"{base}/sections/{pair.section}/{pair.layer}"
    has_ref = bool(m.get("reference_image")) and rec is not None and display
    row_ = row(pair, project, display, base)
    return {**row_, "project": project["name"], "matrix": d["matrix"] if d.get("matrix") else None,
            "centre_um": centre_um(pair, rec), "residual": residual,
            "start": None if not start else {"matrix": np.asarray(start["matrix"], float)[:2].tolist()
                                              if start.get("matrix") else None, "tier": start.get("tier") or "pending",
                                              "residual_um": start.get("residual_p90_um"), "source": start.get("source")},
            "candidates": candidates(m, d), "cross_checks": cross_checks(m), "decision": pair.decision and
            {"by": pair.decision.get("by"), "at": pair.decision.get("at"), "note": pair.decision.get("note")},
            "saved": d.get("saved"), "image": image,
            "reference": {"label": (m.get("reference_image") or {}).get("source") or "Reference image",
                          "tiles": f"{sec}/tiles/reference/{{z}}/{{x}}/{{y}}.jpg"} if has_ref else None,
            "points": {"url": f"{sec}/points", "count": e["n_points"], "diameter_um": SPOT_DIAMETER_UM if unit == "spot" else 0,
                       "unit": unit, "legend": [{"code": 0, "label": {"spot": "spots", "cell": "cells"}.get(unit, unit)}]},
            "picture": None, "correctable": rec is not None and image is not None,
            "why_not": None if rec is not None and image is not None else
            ("This section has no transform to correct." if rec is None else "The tissue image cannot be opened."),
            "notes": m.get("notes") or [], "limits": lim, "quality": quality(pair, rec, m, d),
            "residual_map": f"{sec}/residual_map" if window_map_of(m) else None}


def candidates(m: dict, d: dict) -> list:
    out = []
    for c in m.get("candidates") or []:
        k = c.get("keypoints") or {}
        out.append({"id": c.get("name") or c.get("candidate"), "proposer": c.get("proposer") or c.get("family") or "",
                    "label": c.get("method") or c.get("name") or c.get("candidate") or "",
                    "tier": c.get("tier") or "pending", "fitted_um": k.get("fit_p90_um"),
                    "unseen_um": k.get("unseen_p90_um", c.get("residual_p90_um")), "n_unseen": k.get("n_unseen") or 0,
                    "chosen": bool(c.get("name") and d.get("proposer") and c["name"].split("+")[0] in d["proposer"]),
                    "beat_start": (c.get("improvement") or {}).get("lower_um") is not None and
                    (c["improvement"]["lower_um"] or 0) > 0 if c.get("improvement") else None,
                    "note": c.get("fitted_on")})
    return out


def cross_checks(m: dict) -> list:
    out = []
    for c in m.get("cross_checks") or []:
        limit = c.get("limit_um")
        note = f"{c['source'].replace('_', ' ')} agrees within {c['median_um']} um" if not c.get("flag") else \
            f"{c['source'].replace('_', ' ')} is {c['median_um']} um from the kept alignment, above the {limit} um limit"
        out.append({"id": f"{c['source']}:{c['kind']}", "label": c["source"].replace("_", " "), "value_um": c.get("median_um"),
                    "limit_um": limit, "flag": bool(c.get("flag")), "note": note})
    return out


def parse_matrix_param(value: str | None) -> np.ndarray:
    if not value:
        return np.eye(3)
    parts = value.split(",")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        nums = []
    if len(nums) != 6:
        raise Invalid("m is six numbers: a, b, tx, c, d, ty")
    return np.vstack([np.array(nums).reshape(2, 3), [0, 0, 1]])


def thin(n: int) -> np.ndarray | None:
    if n <= MAX_POINTS:
        return None
    return np.sort(np.random.default_rng(0).choice(n, MAX_POINTS, replace=False))


def points_buffer(pair: Pair, frame: str, m: np.ndarray) -> tuple[bytes, dict]:
    d = pair.doc
    xy = layer_xy(pair)
    total = len(xy)
    rec = record_from(d)
    if frame == "start":
        start = pair.measurement.get("start")
        rec = {"matrix": start["matrix"]} if start and start.get("matrix") else {"matrix": np.eye(3).tolist()}
    elif frame != "stored":
        raise Invalid("frame is stored or start")
    keep = thin(total)
    if keep is not None:
        xy = xy[keep]
    out = apply_transform(rec, xy) if rec is not None and len(xy) else np.zeros((0, 2))
    out = out @ m[:2, :2].T + m[:2, 2]
    data = out[:, 0].astype("<f4").tobytes() + out[:, 1].astype("<f4").tobytes() + np.zeros(len(out), "<u2").tobytes()
    unit = d["unit"]
    legend = [{"code": 0, "label": {"spot": "spots", "cell": "cells"}.get(unit, unit)}]
    return data, {"X-Point-Count": str(len(out)), "X-Point-Total": str(total),
                  "X-Point-Diameter-Um": str(SPOT_DIAMETER_UM if unit == "spot" else 0), "X-Legend": json.dumps(legend)}


def tissue_tile(pair: Pair, z: int, x: int, y: int) -> bytes:
    if not pair.display():
        raise NotDisplayable("The data-use terms of this project forbid showing its images.")
    try:
        return tile_jpeg(pair.pyramid(), z, x, y)
    except IndexError as exc:
        raise NotFound(str(exc)) from None


def thumbnail(pair: Pair) -> bytes:
    if not pair.display():
        raise NotDisplayable("The data-use terms of this project forbid showing its images.")
    pyr = pair.pyramid()
    um = max(pyr.width, pyr.height) * pyr.um_per_px / THUMB_SIDE
    img = pyr.at_resolution(um)
    return imagecodecs.jpeg_encode(np.ascontiguousarray(img), level=80)


def _to_layer(rec: dict, q: np.ndarray) -> np.ndarray:
    post = dict.get(rec, "post")
    if post is not None:
        inv = np.linalg.inv(np.asarray(post, float))
        q = q @ inv[:2, :2].T + inv[:2, 2]
    base = np.linalg.inv(base_matrix(rec))
    warp = dict.get(rec, "warp")
    qb = q
    if warp:
        field = warp_field(warp)
        for _ in range(8):
            qb = q - field(qb)
    return qb @ base[:2, :2].T + base[:2, 2]


def reference_tile(pair: Pair, z: int, x: int, y: int) -> bytes:
    if not pair.display():
        raise NotDisplayable("The data-use terms of this project forbid showing its images.")
    rec = record_from(pair.doc)
    ref = pair.supplied().reference
    if rec is None or ref is None:
        raise NotFound("This section has no reference image to show.")
    pyr = pair.pyramid()
    if not 0 <= z < pyr.n_levels:
        raise NotFound(f"z={z} is outside 0..{pyr.n_levels - 1}")
    level = pyr.n_levels - 1 - z
    H, W = pyr.level_shapes[level]
    x0, y0 = x * SERVE_TILE, y * SERVE_TILE
    if x < 0 or y < 0 or x0 >= W or y0 >= H:
        raise NotFound(f"tile ({x}, {y}) is outside level {z}")
    w, h = min(SERVE_TILE, W - x0), min(SERVE_TILE, H - y0)
    lum_x, lum_y = pyr.level_um_per_px_xy(level)
    jj, ii = np.meshgrid(np.arange(w), np.arange(h))
    q = np.c_[((x0 + jj.ravel() + 0.5) * lum_x), ((y0 + ii.ravel() + 0.5) * lum_y)]
    lay = _to_layer(rec, q)
    px = (lay - np.asarray(ref.origin_um)) / ref.um_per_px - 0.5
    img = ref.image if ref.image.ndim == 3 else np.repeat(ref.image[..., None], 3, axis=2)
    out = cv2.remap(np.ascontiguousarray(img[..., :3]), px[:, 0].reshape(h, w).astype(np.float32),
                    px[:, 1].reshape(h, w).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                    borderValue=(255, 255, 255))
    return imagecodecs.jpeg_encode(np.ascontiguousarray(out), level=85)


def correction_of(raw) -> frames.Correction:
    try:
        return raw if isinstance(raw, frames.Correction) else frames.Correction.model_validate(raw)
    except ValueError as exc:
        raise Invalid(str(exc).splitlines()[0] if str(exc) else "The correction is not valid.") from None


def corrected(pair: Pair, correction: frames.Correction) -> tuple[dict, dict]:
    current = record_from(pair.doc)
    if current is None:
        raise Refused("This section has no transform to correct.")
    xy = layer_xy(pair)
    centre = np.median(apply_transform(current, xy), axis=0) if len(xy) else np.zeros(2)
    return record_of(frames.corrected(current, correction, centre)), current


def stored_part(pair: Pair) -> int | None:
    windows = (pair.measurement.get("measurement") or {}).get("windows")
    if windows is None:
        windows = "report" if pair.doc.get("source") == "proposed" else "all"
    return REPORT if windows == "report" else None


def measure_outcome(pair: Pair, rec: dict) -> dict:
    mol = pair.molecular()
    e = pair.entry
    source = "fit" if stored_part(pair) == REPORT else "supplied"
    try:
        return propose_entry.align(mol.xy, None, e["tissue_image"], he_um_per_px=e.get("tissue_um_per_px_declared"),
                                   nuclei_positions=pair.nuclei(), pairing=mol.pairing, unit=mol.unit,
                                   settings=pair.settings(), seed=e.get("seed", 0), start=rec, search=False,
                                   start_source=source, supplied_files=mol.files)
    except (InputError, readers.ReaderError, ValueError, OSError) as exc:
        raise Refused(f"The corrected frame could not be measured: {' '.join(str(exc).split())[:200]}") from None


def measure_record(pair: Pair, rec: dict) -> dict:
    outcome = measure_outcome(pair, rec)
    r = outcome["result"]
    kept = (outcome.get("keypoints") or {}).get("kept") or {}
    measured = r.get("residual_p90_um") is not None
    return {"measured": measured, "tier": r.get("tier") or "pending", "residual_um": r.get("residual_p90_um"),
            "reason": None if measured else r.get("reason") or "the alignment could not be measured",
            "fitted_um": kept.get("fit_p90_um"), "n_unseen": kept.get("n_unseen") or r.get("n_landmarks"),
            "outcome": outcome}


def measurement(pair: Pair, correction: frames.Correction) -> tuple[dict, dict]:
    out, rec, _ = measured(pair, correction)
    return out, rec


def measured(pair: Pair, correction: frames.Correction) -> tuple[dict, dict, dict]:
    rec, current = corrected(pair, correction)
    with pair.lock:
        r = measure_record(pair, rec)
    d = pair.doc
    lim = pair.limits()
    tier = r["tier"] if r["measured"] else "pending"
    shown = api_tier({"tier": tier, "residual_um": r["residual_um"]}, lim)
    fit_err = None
    if correction.landmarks is not None:
        fit_err = round(frames.landmark_error(correction.landmarks, base_matrix(rec)), 2)
    out = {"measured": r["measured"], "reason": r["reason"], "tier": shown, "residual_um": r["residual_um"],
           "fitted_um": r["fitted_um"], "n_unseen": r["n_unseen"],
           "n_pairs": None if correction.landmarks is None else len(correction.landmarks),
           "landmark_fit_um": fit_err, "matrix": None if rec.get("warp") else np.asarray(rec["matrix"], float)[:2].tolist(),
           "current": {"tier": api_tier(d, lim), "residual_um": d["residual_um"]}}
    return out, rec, r["outcome"]


def save(pair: Pair, correction: frames.Correction, replace_warp: bool, by: str, why: str | None = None) -> tuple[dict, dict]:
    d = pair.doc
    if d.get("warp") and not replace_warp and (correction.matrix is not None or correction.landmarks is not None):
        raise Conflict("This section's frame is non-rigid. A matrix or landmark correction would replace the warp with a "
                       "rigid frame; confirm that, or use a nudge, flip or rotation, which apply after the warp.")
    meas, rec, outcome = measured(pair, correction)
    new = transform_document(pair.section, pair.layer, pair.molecular().unit, outcome, pair.settings(),
                             pair.root)
    new.update(proposer="manual", source="manual", saved={"by": by, "at": now()})
    new["history"] = list(d.get("history") or []) + [audit_module.history_entry("correction", by, why, new, pair.decision)]
    if d.get("audit"):
        new["audit"] = d["audit"]
    record = measurement_document(outcome)
    old = pair.measurement
    record["start"] = old.get("start") or {"matrix": record_from(d) and (record_from(d).get("matrix") or record_from(d).get("base_matrix")),
                                           "source": d["source"], "tier": d["tier"], "residual_p90_um": d["residual_um"]}
    commit_revision(pair.folder, new, record)
    (pair.folder / "decision.json").unlink(missing_ok=True)
    return meas, new


def without_warp(pair: Pair, by: str | None = None) -> dict:
    d = pair.doc
    rec = frames.record_from_doc({"matrix": d["matrix"]})
    with pair.lock:
        outcome = measure_outcome(pair, rec)
    new = transform_document(pair.section, pair.layer, pair.molecular().unit, outcome, pair.settings(), pair.root)
    new.update(proposer=(d.get("proposer") or "").replace(">elastic", "") or None, source=d["source"])
    by = by or audit_module.user_name()
    new["history"] = list(d.get("history") or []) + [
        audit_module.history_entry("re-run", by, "the warp was dropped because methods.allow_warp is off", new, pair.decision)]
    if d.get("audit"):
        new["audit"] = d["audit"]
    record = measurement_document(outcome)
    record["start"] = pair.measurement.get("start") or record.get("start")
    if record["start"] is None:
        record.pop("start")
    commit_revision(pair.folder, new, record)
    return new


def record_decision(pair: Pair, decision: str, note: str | None, by: str) -> dict:
    if decision not in ("accepted", "flagged"):
        raise Invalid("A decision is accepted or flagged.")
    doc = {"decision": decision, "by": by, "at": now(), "note": note}
    write_json(pair.folder / "decision.json", doc)
    return doc
