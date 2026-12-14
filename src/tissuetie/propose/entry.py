import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from .. import cost
from ..settings import Settings

from ..pyramid import build_pyramid, open_plain, open_pyramid
from ..tissue import POROUS, find_tissue
from . import readers, reference_reader
from . import run as proposers
from . import supplied as supplied_inputs
from .base import Reference, guess_kind


def _points(value) -> np.ndarray:
    if isinstance(value, (str, Path)):
        path = Path(value)
        frame = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)
        for names in (("x", "y"), ("x_um", "y_um"), ("x_centroid", "y_centroid")):
            if set(names) <= set(frame.columns):
                return frame[list(names)].to_numpy(float)
        raise ValueError(f"{path.name}: needs columns x and y (or x_um and y_um), found {list(frame.columns)}. Name the columns of the positions in micrometres x and y.")
    arr = np.asarray(value, float)
    if arr.ndim != 2 or arr.shape[1] != 2:
        raise ValueError("layer positions are an (n, 2) array of micrometres. Give the positions as two columns.")
    return arr


def _reference(value, um_per_px: float | None, kind: str | None) -> Reference:
    if um_per_px is None:
        raise ValueError("the reference image needs its pixel size in micrometres per pixel. Give --reference-um-per-px.")
    if isinstance(value, (str, Path)):
        with cost.stage("reference_read"):
            image, reduction = reference_reader.read(Path(value))
        um_per_px *= reduction
        name = Path(value).name
    else:
        image, name = np.asarray(value), "array"
    return Reference(image, float(um_per_px), kind or guess_kind(image), (0.0, 0.0), name)


def align(layer_positions, reference_image, he_image, *, reference_um_per_px: float | None = None, he_um_per_px: float | None = None,
          reference_kind: str | None = None, nuclei_positions=None, start=None, pairing: str = "serial_section",
          unit: str = "spots", settings: Settings | None = None, seed: int = 0, scales=(1.0,), elastic: bool = False,
          work_dir: Path | None = None, supplied_files: supplied_inputs.Files | None = None, search: bool = True,
          start_source: str | None = None, on_open=None, pixel_size_confirmed: bool = False,
          allow_warp: bool = True) -> dict:
    """Propose and measure the frame that places a molecular layer on an H&E image, from plain arguments and no
    dataset description.

    LAYER_POSITIONS is an (n, 2) array of the layer's positions in micrometres, or a CSV or parquet table with x and y.
    REFERENCE_IMAGE is an image in the layer's own frame (an array or a PNG, JPEG or TIFF path) whose pixels are
    REFERENCE_UM_PER_PX micrometres, with its top left corner at the layer's origin. HE_IMAGE is an OME-TIFF pyramid
    written by this package or a TIFF (with HE_UM_PER_PX when the file does not carry it). START is a transform record
    (layer micrometres to image micrometres; default the identity). REFERENCE_IMAGE may be None: only the footprint and
    nucleus proposers then run. Returns the outcome `propose.run.run` gives: the
    transform, its measured tier and residuals, every candidate with its numbers, the keypoint evidence, the
    cross-checks and the reasons it needs review. SUPPLIED_FILES (a `supplied.Files`) names the vendor files that carry
    the layer's own alignment information: scale factors, positions, a reference image, a Loupe alignment, an Explorer
    matrix or keypoints. ON_OPEN, when given, is called with the open image and the outcome before the image is closed."""
    xy = _points(layer_positions)
    nuclei = None if nuclei_positions is None else _points(nuclei_positions)
    ref = None if reference_image is None else _reference(reference_image, reference_um_per_px, reference_kind)
    path = Path(he_image)
    own = None
    try:
        with cost.stage("open_or_build_pyramid"):
            try:
                pyr = open_pyramid(path)
            except Exception:
                if path.suffix.lower() in (".tif", ".tiff", ".gz"):
                    own = tempfile.TemporaryDirectory(dir=work_dir)
                    dest = Path(own.name) / "he.ome.tiff"
                    build_pyramid(path, dest, um_per_px_declared=he_um_per_px)
                    pyr = open_pyramid(dest)
                else:
                    pyr = open_plain(path, he_um_per_px)
        with pyr:
            given = None if supplied_files is None else supplied_inputs.load(supplied_files, pyr.um_per_px)
            if start is None and start_source is None:
                given_start = supplied_inputs.supplied_start(given, pyr.um_per_px)
                if given_start is not None:
                    start, start_source = given_start.transform, "supplied"
            if start_source is None:
                declared = start is None and pairing == "same_section" and supplied_files is not None \
                    and supplied_files.positions is not None and supplied_files.scalefactors is not None
                start_source = "supplied" if declared else "fit"
            with cost.stage("tissue_mask"):
                mask = find_tissue(pyr, POROUS)
            task = proposers.Task(pyr, mask, xy, nuclei, start or {"matrix": np.eye(3).tolist()},
                                  start_source, pairing, unit, settings or Settings(), seed=seed, search=search,
                                  scales=tuple(scales), reference=ref, elastic=bool(elastic and allow_warp), supplied=given,
                                  pixel_size_confirmed=pixel_size_confirmed, allow_warp=allow_warp)
            outcome = proposers.run(task)
            outcome["he_um_per_px"] = pyr.um_per_px
            if on_open is not None:
                on_open(pyr, outcome)
            return outcome
    finally:
        if own is not None:
            own.cleanup()


def to_json(outcome: dict) -> str:
    return json.dumps(outcome, indent=1, default=lambda v: v.tolist() if isinstance(v, np.ndarray) else str(v))
