from dataclasses import dataclass, replace

import numpy as np
from scipy import ndimage
from scipy.optimize import linear_sum_assignment

from ..pyramid import Pyramid
from ..tissue import TissueMask, dilate
from . import image_features as feat
from .base import Candidate, Reference
from .footprint import coarse_candidates

JOIN_UM = 400.0
MIN_SHARE_OF_LARGEST = 0.05
BOX_PAD_SHARE = 0.08
MIN_IOU = 0.15


@dataclass
class Piece:
    index: int
    box_um: tuple
    area_um2: float
    mask: np.ndarray

    def describe(self) -> dict:
        return {"index": self.index, "box_um": [round(v, 1) for v in self.box_um], "area_um2": round(self.area_um2)}


def split(tissue: TissueMask) -> list[Piece]:
    """The separate tissue pieces of a slide image: connected components of the tissue mask joined across gaps under
    JOIN_UM, smaller than MIN_SHARE_OF_LARGEST of the largest dropped, ordered left to right."""
    um = tissue.um_per_px
    joined = dilate(tissue.mask, JOIN_UM / 2 / um)
    labels, n = ndimage.label(joined)
    if n == 0:
        return []
    areas = ndimage.sum(tissue.mask, labels, range(1, n + 1)) * um * um
    out = []
    for i in range(1, n + 1):
        if areas[i - 1] < MIN_SHARE_OF_LARGEST * areas.max():
            continue
        m = tissue.mask & (labels == i)
        rows, cols = np.where(m)
        pad = BOX_PAD_SHARE * max(np.ptp(rows), np.ptp(cols)) * um
        x0, y0 = max(0.0, cols.min() * um - pad), max(0.0, rows.min() * um - pad)
        x1 = min(tissue.mask.shape[1] * um, (cols.max() + 1) * um + pad)
        y1 = min(tissue.mask.shape[0] * um, (rows.max() + 1) * um + pad)
        out.append(Piece(0, (x0, y0, x1 - x0, y1 - y0), float(areas[i - 1]), m))
    out.sort(key=lambda p: p.box_um[0])
    return [replace(p, index=k) for k, p in enumerate(out)]


def assign(pieces: list[Piece], tissue: TissueMask, footprints: dict[str, np.ndarray]) -> dict:
    """The one-to-one match of layer sections to pieces that maximises the footprint overlap (the best of the
    orientations and translations `coarse_candidates` tries), refusing pairs under MIN_IOU. Returns
    {section: {"piece", "iou"}} and the sections left without a piece."""
    names = list(footprints)
    score = np.zeros((len(names), len(pieces)))
    for j, p in enumerate(pieces):
        cropped = replace(tissue, mask=p.mask)
        for i, name in enumerate(names):
            found = coarse_candidates(footprints[name], cropped, {"matrix": np.eye(3).tolist()})
            score[i, j] = found[0]["coarse_iou"] if found else 0.0
    rows, cols = linear_sum_assignment(-score)
    out = {names[i]: {"piece": int(j), "iou": round(float(score[i, j]), 4)} for i, j in zip(rows, cols)
           if score[i, j] >= MIN_IOU}
    return {"assigned": out, "unassigned": [n for n in names if n not in out], "scores": score.round(4).tolist()}


def propose_for_pieces(pyr: Pyramid, tissue: TissueMask, references: dict[str, Reference],
                       footprints: dict[str, np.ndarray], seed: int = 0, scales=(1.0,)) -> dict:
    """Each section's reference matched to the H&E inside its piece's box only, so a section is never fitted to a
    neighbour's tissue. Returns {"pieces", "assignment", "candidates": {section: [Candidate]},
    "matches": {section: Matches}}."""
    pieces = split(tissue)
    assignment = assign(pieces, tissue, footprints) if pieces else {"assigned": {}, "unassigned": list(footprints)}
    candidates, matches = {}, {}
    for name, a in assignment["assigned"].items():
        piece = pieces[a["piece"]]
        m = feat.match(references[name], pyr, roi=piece.box_um, scales=scales)
        if m is None:
            continue
        matches[name] = m
        candidates[name] = [replace_piece(c, a["piece"]) for c in feat.fit_candidates(m, seed)]
    return {"pieces": [p.describe() for p in pieces], "assignment": assignment, "candidates": candidates,
            "matches": matches}


def replace_piece(c: Candidate, index: int) -> Candidate:
    c.evidence = {**c.evidence, "piece": index}
    return c
