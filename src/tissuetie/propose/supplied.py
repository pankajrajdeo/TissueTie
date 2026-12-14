from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .. import cost
from . import readers, reference_reader
from .base import Candidate, Reference, guess_kind
from .nucleus_density import FIT, WINDOW_UM


PIXEL_NOTE = "Pixel size disagreement: "
EXPLORER_NOTE = "Explorer alignment matrix: "
UNIT_NOTE = "Coordinate unit: "
NOTE_PREFIXES = (PIXEL_NOTE, EXPLORER_NOTE, UNIT_NOTE)


@dataclass
class Correspondences:
    """Paired points a person or a vendor tool placed: LAYER_UM in the layer's frame, IMAGE_UM in the H&E pyramid's."""

    name: str
    layer_um: np.ndarray
    image_um: np.ndarray

    @property
    def colour(self) -> np.ndarray:
        return (np.floor(self.image_um / WINDOW_UM).astype(int).sum(axis=1) % 2).astype(int)

    @property
    def window(self) -> np.ndarray:
        return np.floor(self.image_um / WINDOW_UM).astype(int)

    def part(self, colour: int) -> "Correspondences":
        k = self.colour == colour
        return Correspondences(self.name, self.layer_um[k], self.image_um[k])


@dataclass
class Supplied:
    reference: Reference | None = None
    reference_info: dict | None = None
    fixed_um_per_px: float | None = None
    explorer: np.ndarray | None = None
    correspondences: list = field(default_factory=list)
    notes: list = field(default_factory=list)


@dataclass
class Files:
    """The files that carry a section's own alignment information, already resolved to paths."""

    scalefactors: Path | None = None
    positions: Path | None = None
    reference_image: Path | None = None
    reference_um_per_px: float | None = None
    reference_kind: str | None = None
    explorer_alignment: Path | None = None
    keypoints: Path | None = None
    loupe: Path | None = None


SAME_IMAGE_BAND = 0.10


def _is_that_image(declared: float, scalefactors: dict, positions, implied: float) -> bool:
    """Whether DECLARED reads as a mistyped pixel size of the Space Ranger hires or lowres image the scale factors describe:
    within SAME_IMAGE_BAND of that image's size but more than 1 percent from it. A declared size far from both is another image
    (a counts image of the bins, a fluorescence image), which the scale factors say nothing about."""
    sizes = [implied]
    try:
        sizes.append(readers.reference_um_per_px(scalefactors, positions, "lowres")[0])
    except readers.ReaderError:
        pass
    return any(0.01 * min(declared, v) < abs(declared - v) <= SAME_IMAGE_BAND * min(declared, v) for v in sizes)


def load(files: Files, he_um_per_px: float, layer_xy: np.ndarray | None = None) -> Supplied:
    """The reference image and placements FILES name, read with `readers`; a file that is named but missing or
    unreadable is a note, never a silent skip. HE_UM_PER_PX is the H&E pyramid's base pixel size, the unit of the image
    pixels in the placements."""
    a = files
    out = Supplied()
    sf_path, pos_path = a.scalefactors, a.positions
    scalefactors = positions = None
    try:
        if sf_path is not None:
            scalefactors = readers.read_scalefactors(sf_path)
        if pos_path is not None:
            positions = readers.read_positions(pos_path)
    except (readers.ReaderError, OSError) as exc:
        out.notes.append(str(exc))
    ref_path = a.reference_image
    if ref_path is not None:
        try:
            um = a.reference_um_per_px
            how = "declared"
            implied = implied_how = None
            if scalefactors is not None:
                try:
                    implied, implied_how = readers.reference_um_per_px(scalefactors, positions)
                except readers.ReaderError:
                    if um is None:
                        raise
            if um is None and implied is not None:
                um, how = implied, implied_how
            elif um is not None and implied and _is_that_image(um, scalefactors, positions, implied):
                out.notes.append(f"{PIXEL_NOTE}{ref_path.name}: the declared reference pixel size is {um:.5g} um but the scale "
                                 f"factors give {implied:.5g} um ({implied_how}); the declared value is used.")
            if positions is not None and scalefactors is not None:
                out.notes += [PIXEL_NOTE + n + "." for n in readers.full_resolution_um_per_px(scalefactors, positions)[2]]
            own = readers.file_pixel_sizes(ref_path)
            if um is not None and own:
                source, value = next(iter(own.items()))
                if abs(value - um) > 0.01 * min(value, um):
                    out.notes.append(f"{PIXEL_NOTE}{ref_path.name} declares {value:.5g} um per pixel ({source}) but "
                                     f"{um:.5g} um ({how}) is used for the reference image.")
            with cost.stage("reference_read"):
                image, reduction = reference_reader.read(ref_path)
            if reference_reader.LAST_NOTE:
                out.notes.append(reference_reader.LAST_NOTE)
            kind = a.reference_kind or guess_kind(image)
            if um is None:
                out.reference = Reference(image, 1.0, kind, (0.0, 0.0), ref_path.name, size_estimated=True)
                out.reference_info = {**out.reference.describe(), "pixel_size_from": "estimated from the match to the H&E", "reduction": reduction}
                out.notes.append(f"{PIXEL_NOTE}{ref_path.name}: the reference pixel size is not declared and the scale factors and "
                                 "positions do not give it, so it is estimated from the match of the reference to the H&E, "
                                 "which assumes the layer's micrometres and the H&E's are the same unit; --reference-um-per-px "
                                 "gives it directly.")
            else:
                out.reference = Reference(image, float(um) * reduction, kind, (0.0, 0.0), ref_path.name)
                out.reference_info = {**out.reference.describe(), "pixel_size_from": how, "reduction": reduction}
                out.fixed_um_per_px = float(um)
        except (readers.ReaderError, OSError) as exc:
            out.notes.append(str(exc))
    elif a.reference_um_per_px:
        out.fixed_um_per_px = float(a.reference_um_per_px)
    for read in (lambda: _explorer(out, a), lambda: _keypoints(out, a, he_um_per_px),
                 lambda: _loupe_placements(out, a, positions, scalefactors, he_um_per_px)):
        try:
            read()
        except (readers.ReaderError, OSError, ValueError) as exc:
            out.notes.append(str(exc))
    out.notes += _scale_notes(out, he_um_per_px, a.explorer_alignment.name if a.explorer_alignment else "")
    return out


def explorer_implied_um_per_px(matrix: np.ndarray, fixed_um_per_px: float) -> float:
    return float(np.sqrt(abs(np.linalg.det(np.asarray(matrix)[:2, :2])))) * float(fixed_um_per_px)


def _scale_notes(out: Supplied, he_um_per_px: float, explorer_name: str = "") -> list[str]:
    fixed = out.fixed_um_per_px
    notes = []
    if out.explorer is not None and not fixed:
        notes.append(f"{EXPLORER_NOTE}{explorer_name} was read but not used, because its pixels are Xenium pixels and the Xenium "
                     "pixel size is not known. Give --reference-um-per-px, or run from the Xenium folder that holds "
                     "experiment.xenium.")
    if out.explorer is not None and fixed:
        implied = explorer_implied_um_per_px(out.explorer, fixed)
        read = (f"{EXPLORER_NOTE}{explorer_name} was read: it maps H&E pixels to Xenium pixels of {fixed:.5g} um with a scale of "
                f"{implied / fixed:.5g}, which implies {implied:.5g} um per H&E pixel")
        if abs(implied - he_um_per_px) > 0.01 * min(implied, he_um_per_px):
            notes.append(f"{read}; the placement as the matrix gives it is a candidate, and so is the placement rescaled by "
                         f"{implied / he_um_per_px:.5g} (the implied over the image's declared pixel size), which rests on the "
                         "assumption that the image is a resampled copy of the one the matrix was made on; both are measured "
                         "like any other candidate.")
            notes.append(f"{PIXEL_NOTE}the Explorer alignment matrix with the Xenium pixel size of {fixed:.5g} um implies "
                         f"{implied:.5g} um per H&E pixel but the H&E image has {he_um_per_px:.5g} um per pixel.")
        else:
            notes.append(f"{read}, the pixel size of the H&E image; it is measured as a candidate like any other.")
    for c in out.correspondences:
        if c.name != "keypoints" or len(c.layer_um) < 3:
            continue
        a = np.c_[c.layer_um, np.ones(len(c.layer_um))]
        coef, *_ = np.linalg.lstsq(a, c.image_um, rcond=None)
        implied = he_um_per_px / float(np.sqrt(abs(np.linalg.det(coef[:2].T))))
        if abs(implied - he_um_per_px) > 0.01 * min(implied, he_um_per_px):
            notes.append(f"{PIXEL_NOTE}the Explorer keypoints imply {implied:.5g} um per H&E pixel but the H&E image has "
                         f"{he_um_per_px:.5g} um per pixel.")
    return notes


def _explorer(out: Supplied, a: Files) -> None:
    path = a.explorer_alignment
    if path is not None:
        out.explorer = readers.read_explorer_matrix(path)


def _keypoints(out: Supplied, a: Files, he_um_per_px: float) -> None:
    path = a.keypoints
    if path is None:
        return
    if not out.fixed_um_per_px:
        raise readers.ReaderError(f"{path.name}: keypoints in fixed-image pixels need the pixel size of the Xenium image. "
                                  "Give --reference-um-per-px, or run from the Xenium folder that holds experiment.xenium.")
    rows = readers.read_keypoints(path)
    out.correspondences.append(Correspondences("keypoints", rows[:, :2] * out.fixed_um_per_px, rows[:, 2:] * he_um_per_px))


def _loupe_placements(out: Supplied, a: Files, positions, scalefactors, he_um_per_px: float) -> None:
    path = a.loupe
    if path is not None:
        out.correspondences.append(_loupe(readers.read_loupe(path), positions, scalefactors, he_um_per_px))


def _loupe(loupe: readers.Loupe, positions, scalefactors, he_um_per_px: float) -> Correspondences:
    if positions is None or scalefactors is None:
        raise readers.ReaderError("a Loupe alignment places spots by array row and column, so the positions file and the "
                                  "scale factors are needed to give the spots' micrometre coordinates. Run from the "
                                  "Space Ranger spatial folder.")
    um_full = readers.full_resolution_um_per_px(scalefactors, positions)[0]
    joined = loupe.oligo.merge(positions, left_on=["row", "col"], right_on=["array_row", "array_col"])
    if len(joined) < 3:
        raise readers.ReaderError(f"only {len(joined)} of the Loupe alignment's {len(loupe.oligo)} spots match the positions "
                                  "file's array rows and columns and 3 are needed. Use the Loupe file and the positions "
                                  "file of the same slide and area.")
    layer = joined[["pxl_col_in_fullres", "pxl_row_in_fullres"]].to_numpy(float) * um_full
    image = joined[["imageX", "imageY"]].to_numpy(float) * he_um_per_px
    return Correspondences("loupe", layer, image)


def explorer_candidates(matrix: np.ndarray, fixed_um_per_px: float, he_um_per_px: float) -> list[Candidate]:
    """The Xenium Explorer image alignment file as a layer-to-image transform. The file maps H&E pixels to Xenium
    pixels (verified by measurement on three software versions, docs/FORMATS.md), so the layer's micrometres go to
    the H&E's by its inverse."""
    to_px = np.diag([1 / fixed_um_per_px, 1 / fixed_um_per_px, 1.0])
    to_um = np.diag([he_um_per_px, he_um_per_px, 1.0])
    full = to_um @ np.linalg.inv(matrix) @ to_px
    out = [Candidate(name="explorer.alignment_file", proposer="supplied", family="supplied",
                     method="Xenium Explorer alignment matrix, H&E pixels to Xenium pixels",
                     fitted_on="supplied by the file", transform={"matrix": full.round(8).tolist()},
                     evidence={"matrix_px": np.asarray(matrix).round(8).tolist()})]
    implied = explorer_implied_um_per_px(matrix, fixed_um_per_px)
    if abs(implied - he_um_per_px) > 0.01 * min(implied, he_um_per_px):
        ratio = implied / he_um_per_px
        rescaled = np.diag([implied, implied, 1.0]) @ np.linalg.inv(matrix) @ to_px
        out.append(Candidate(name="explorer.alignment_file_rescaled", proposer="supplied", family="supplied",
                             method=f"Xenium Explorer alignment matrix rescaled by {ratio:.5g}, resting on the assumption that "
                                    "the image is a resampled copy of the one the matrix was made on",
                             fitted_on="supplied by the file, rescaled",
                             transform={"matrix": rescaled.round(8).tolist()},
                             evidence={"matrix_px": np.asarray(matrix).round(8).tolist(), "rescale_ratio": round(ratio, 8),
                                       "implied_um_per_px": round(implied, 8), "declared_um_per_px": float(he_um_per_px),
                                       "assumption": "the H&E image is a resampled copy of the image the matrix was made on"}))
    return out


def supplied_start(given: Supplied | None, he_um_per_px: float) -> Candidate | None:
    """The layer-to-image transform the vendor's own files give: the Explorer matrix as given, else an affine through all
    of the supplied placements. None when the files carry none."""
    if given is None:
        return None
    if given.explorer is not None and given.fixed_um_per_px:
        return explorer_candidates(given.explorer, given.fixed_um_per_px, he_um_per_px)[0]
    for c in given.correspondences:
        if len(c.layer_um) < 3:
            continue
        a = np.c_[c.layer_um, np.ones(len(c.layer_um))]
        coef, *_ = np.linalg.lstsq(a, c.image_um, rcond=None)
        m = np.eye(3)
        m[:2, :] = coef.T
        return Candidate(name=f"{c.name}.supplied", proposer="supplied", family="supplied",
                         method=f"affine through all {len(c.layer_um)} {c.name} placements", transform={"matrix": m.round(8).tolist()},
                         fitted_on="supplied by the file")
    return None


def correspondence_candidate(c: Correspondences, seed: int = 0) -> Candidate | None:
    """An affine through the placement's pairs in the fit colour (least squares after a robust trim)."""
    fit = c.part(FIT)
    if len(fit.layer_um) < 3:
        return None
    src, dst = fit.layer_um, fit.image_um
    keep = np.ones(len(src), bool)
    m = None
    for _ in range(5):
        a = np.c_[src[keep], np.ones(keep.sum())]
        coef, *_ = np.linalg.lstsq(a, dst[keep], rcond=None)
        m = np.eye(3)
        m[:2, :] = coef.T
        err = np.hypot(*(src @ m[:2, :2].T + m[:2, 2] - dst).T)
        limit = max(3.0 * 1.4826 * float(np.median(err[keep])), 1.0)
        new = err <= limit
        if new.sum() < 3 or (new == keep).all():
            break
        keep = new
    err = np.hypot(*(src[keep] @ m[:2, :2].T + m[:2, 2] - dst[keep]).T)
    return Candidate(name=f"{c.name}.affine", proposer="supplied", family="supplied",
                     method=f"affine through the {c.name} placements", transform={"matrix": m.round(8).tolist()},
                     fitted_on=f"{int(keep.sum())} of {len(src)} placements in the fit windows",
                     evidence={"n_pairs": int(len(c.layer_um)), "n_fit": int(len(src)), "n_used": int(keep.sum()),
                               "fit_residual_median_um": round(float(np.median(err)), 3),
                               "fit_residual_p90_um": round(float(np.percentile(err, 90)), 3)})
