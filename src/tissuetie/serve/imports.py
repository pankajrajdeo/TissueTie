import io
import json

import numpy as np
import pandas as pd

from .. import frames
from ..propose import readers
from ..propose.supplied import Correspondences, explorer_candidates
from .errors import Invalid, Refused

FORMATS = ("explorer_csv", "tissuetie_record", "space_ranger_json")


def _sentence(exc: Exception) -> str:
    return " ".join(str(exc).split())


def affine_through(c: Correspondences) -> np.ndarray:
    src, dst = c.layer_um, c.image_um
    keep = np.ones(len(src), bool)
    m = np.eye(3)
    for _ in range(5):
        coef, *_ = np.linalg.lstsq(np.c_[src[keep], np.ones(keep.sum())], dst[keep], rcond=None)
        m[:2, :] = coef.T
        err = np.hypot(*(src @ m[:2, :2].T + m[:2, 2] - dst).T)
        limit = max(3.0 * 1.4826 * float(np.median(err[keep])), 1.0)
        new = err <= limit
        if new.sum() < 3 or (new == keep).all():
            break
        keep = new
    return m


def matrix_of(pair, fmt: str, text: str) -> np.ndarray:
    entry = pair.entry
    if fmt == "explorer_csv":
        fixed = pair.molecular().fixed_um_per_px
        if not fixed:
            raise Invalid("The Xenium image's pixel size is not known for this section, so its alignment matrix cannot be "
                          "placed in micrometres. Align from the Xenium folder, or give --reference-um-per-px, and import again.")
        try:
            np.loadtxt(io.StringIO(text), delimiter=",", ndmin=2)
        except ValueError:
            raise Invalid("That is not an Explorer alignment: it needs three rows of three comma-separated numbers. Choose "
                          "the he_imagealignment.csv that Xenium Explorer wrote.") from None
        path = pair.folder / "imported_alignment.csv"
        try:
            path.write_text(text)
            matrix = readers.read_explorer_matrix(path)
        except readers.ReaderError as exc:
            raise Invalid("That is not an Explorer alignment: it needs three rows of three finite comma-separated numbers. "
                          "Choose the he_imagealignment.csv that Xenium Explorer wrote.") from None
        finally:
            path.unlink(missing_ok=True)
        return np.asarray(explorer_candidates(matrix, float(fixed), float(entry["he_um_per_px"]))[0].transform["matrix"], float)
    if fmt == "tissuetie_record":
        try:
            doc = json.loads(text)
            matrix = np.asarray(doc["matrix"], float)
            matrix = frames.as_3x3(matrix)
        except (ValueError, KeyError, TypeError) as exc:
            raise Invalid(f"That is not a transform TissueTie wrote: {_sentence(exc)[:120]}. Choose a transform JSON "
                          "from an export.") from None
        return matrix
    mol = pair.molecular()
    files = mol.files
    if files.positions is None or files.scalefactors is None:
        raise Invalid("This section has no Space Ranger positions and scale factors, so a Space Ranger alignment cannot be "
                      "placed on it. Import a different format.")
    path = pair.folder / "imported_loupe.json"
    try:
        path.write_text(text)
        loupe = readers.read_loupe(path)
        positions = readers.read_positions(files.positions)
        scalefactors = readers.read_scalefactors(files.scalefactors)
        from ..propose.supplied import _loupe

        corr = _loupe(loupe, positions, scalefactors, float(entry["he_um_per_px"]))
    except (readers.ReaderError, ValueError) as exc:
        raise Invalid(_sentence(exc)) from None
    finally:
        path.unlink(missing_ok=True)
    return affine_through(corr)


def correction_of(pair, fmt: str, text: str) -> frames.Correction:
    if pair.doc is None:
        raise Refused("This section has no transform to replace.")
    matrix = matrix_of(pair, fmt, text)
    return frames.Correction.model_validate({"matrix": matrix.tolist()})
