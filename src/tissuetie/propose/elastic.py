import importlib.util
import tempfile

import numpy as np

from ..transforms import base_matrix, support_mask

from ..pyramid import Pyramid
from ..tissue import TissueMask
from . import image_features as feat
from .base import Candidate, Reference
from .nucleus_density import FIT, WINDOW_UM
from .warp import WARP_MAX_STRAIN, WARP_SMOOTHING, _max_strain, warp_effect, warp_support

WORK_FLOOR_UM = 4.0
WORK_MAX_PX = 1600
CONTROL_UM = 80.0
MIN_CONTROLS = 12
GRID_UM = 128.0
ITERATIONS = 300
HISTOGRAM_BINS = 32
MAX_SHIFT_UM = 200.0


def available() -> bool:
    return importlib.util.find_spec("itk") is not None and importlib.util.find_spec("cv2") is not None


def _itk_image(a: np.ndarray, spacing: float, dtype=np.float32):
    import itk

    im = itk.image_from_array(np.ascontiguousarray(a, dtype=dtype))
    im.SetSpacing([spacing, spacing])
    im.SetOrigin([spacing / 2, spacing / 2])
    return im


def _reference_in_frame(reference: Reference, prepared: np.ndarray, base: np.ndarray, work_um: float,
                        shape: tuple[int, int]) -> np.ndarray:
    import cv2

    scale_ref = np.array([[reference.um_per_px, 0, reference.origin_um[0] + reference.um_per_px / 2],
                          [0, reference.um_per_px, reference.origin_um[1] + reference.um_per_px / 2], [0, 0, 1.0]])
    to_index = np.array([[1 / work_um, 0, -0.5], [0, 1 / work_um, -0.5], [0, 0, 1.0]])
    a = (to_index @ base @ scale_ref)[:2]
    return cv2.warpAffine(prepared, a, (shape[1], shape[0]), flags=cv2.INTER_LINEAR, borderValue=0)


def _fit_mask(shape: tuple[int, int], work_um: float, tissue: TissueMask) -> np.ndarray:
    import cv2

    rows, cols = np.indices(shape)
    colour = ((np.floor((cols + 0.5) * work_um / WINDOW_UM) + np.floor((rows + 0.5) * work_um / WINDOW_UM)) % 2) == FIT
    support = support_mask(warp_support(tissue))
    grid, um = support
    r = np.minimum((rows * work_um / um).astype(int), grid.shape[0] - 1)
    c = np.minimum((cols * work_um / um).astype(int), grid.shape[1] - 1)
    on = grid[r, c]
    return cv2.erode((colour & on).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0


def _register(fixed: np.ndarray, moving: np.ndarray, mask: np.ndarray, work_um: float, seed: int = 0,
              threads: int | None = None) -> np.ndarray:
    import itk

    from .. import threads as pool

    threads = threads or pool.STATE.get("threads") or 1

    po = itk.ParameterObject.New()
    for kind in ("affine", "bspline"):
        m = po.GetDefaultParameterMap(kind)
        m["Metric"] = ["AdvancedMattesMutualInformation"]
        m["NumberOfHistogramBins"] = [str(HISTOGRAM_BINS)]
        m["MaximumNumberOfIterations"] = [str(ITERATIONS)]
        m["NumberOfResolutions"] = ["3"]
        m["AutomaticTransformInitialization"] = ["false"]
        m["RandomSeed"] = [str(int(seed))]
        m["MaximumNumberOfThreads"] = [str(int(threads))]
        if kind == "bspline":
            m["FinalGridSpacingInPhysicalUnits"] = [str(GRID_UM)]
            m["GridSpacingSchedule"] = ["4", "2", "1"]
        po.AddParameterMap(m)
    fixed_img, moving_img = _itk_image(fixed, work_um), _itk_image(moving, work_um)
    mask_img = _itk_image(mask, work_um, dtype=np.uint8)
    _, params = itk.elastix_registration_method(fixed_img, moving_img, parameter_object=po, fixed_mask=mask_img,
                                                number_of_threads=int(threads), log_to_console=False)
    with tempfile.TemporaryDirectory() as folder:
        field = itk.transformix_deformation_field(moving_img, params, output_directory=folder, log_to_console=False)
        return itk.array_from_image(field).astype(float)


def _controls(support, work_um: float, shape: tuple[int, int]) -> np.ndarray:
    grid, um = support
    h, w = shape[0] * work_um, shape[1] * work_um
    xs = np.arange(CONTROL_UM / 2, w, CONTROL_UM)
    ys = np.arange(CONTROL_UM / 2, h, CONTROL_UM)
    pts = np.array([(x, y) for y in ys for x in xs])
    r = np.minimum((pts[:, 1] / um).astype(int), grid.shape[0] - 1)
    c = np.minimum((pts[:, 0] / um).astype(int), grid.shape[1] - 1)
    return pts[grid[r, c]]


def _sample(field: np.ndarray, pts: np.ndarray, work_um: float) -> np.ndarray:
    from scipy.ndimage import map_coordinates

    cols, rows = pts[:, 0] / work_um - 0.5, pts[:, 1] / work_um - 0.5
    return np.stack([map_coordinates(field[..., k], [rows, cols], order=1, mode="nearest") for k in (0, 1)], axis=1)


def refine(reference: Reference, pyr: Pyramid, tissue: TissueMask, base: dict, *, invert: bool = False,
           layer_xy: np.ndarray | None = None, seed: int = 0) -> tuple[Candidate | None, dict]:
    """An affine plus B-spline refinement of BASE (a record) registering the reference to the H&E on the fit colour of the
    window checkerboard, mutual information on the prepared images, and the result as a warp record (the displacement
    sampled to thin-plate-spline controls) so the transform reader, the strain bound and the large-warp flag apply
    unchanged. Returns the candidate (None when it is refused) and what was tried."""
    base_m = base_matrix(base)
    extent = max(pyr.width, pyr.height) * pyr.um_per_px
    work_um = max(reference.um_per_px, WORK_FLOOR_UM, extent / WORK_MAX_PX)
    he_rgb, _ = feat._he_view(pyr, (0.0, 0.0, pyr.width * pyr.um_per_px, pyr.height * pyr.um_per_px), work_um)
    he = feat.prepare_he(he_rgb, reference.kind)
    ref_prepared = feat.prepare_reference(reference.image, reference.kind, invert)
    fixed = _reference_in_frame(reference, ref_prepared, base_m, work_um, he.shape)
    mask = _fit_mask(he.shape, work_um, tissue) & (fixed > 0)
    info = {"work_um_per_px": round(work_um, 3), "fit_mask_px": int(mask.sum())}
    if mask.sum() < 2000:
        return None, {**info, "refused": "too little overlap between the reference and the fit windows"}
    field = _register(fixed, he, mask, work_um, seed)
    support = support_mask(warp_support(tissue))
    controls = _controls(support, work_um, he.shape)
    if len(controls) < MIN_CONTROLS:
        return None, {**info, "refused": "too few controls on the tissue"}
    shifts = _sample(field, controls, work_um)
    mag = np.hypot(*shifts.T)
    info["max_shift_um"] = round(float(mag.max()), 2)
    if mag.max() > MAX_SHIFT_UM:
        return None, {**info, "refused": f"a shift over {MAX_SHIFT_UM:g} um"}
    lam = next((x for x in WARP_SMOOTHING if _max_strain(controls, shifts, x) <= WARP_MAX_STRAIN), None)
    if lam is None:
        return None, {**info, "refused": f"strain over {WARP_MAX_STRAIN} at every smoothing"}
    record = {"base_matrix": base_m.tolist(),
              "warp": {"kind": "thin_plate_spline", "controls": controls.round(3).tolist(),
                       "shifts": shifts.round(3).tolist(), "smoothing": lam, "support": warp_support(tissue),
                       "fitted": {"method": "elastix affine then B-spline, mutual information", "controls": int(len(controls)),
                                  "max_strain": round(_max_strain(controls, shifts, lam), 4), "grid_um": GRID_UM,
                                  "work_um_per_px": round(work_um, 3), "window_um": WINDOW_UM}}}
    if layer_xy is not None and len(layer_xy):
        record["warp"]["fitted"].update(warp_effect(record, layer_xy))
    return Candidate(name="elastic.bspline", proposer="elastic", family="warp",
                     method="ITK-elastix affine and B-spline refinement on the fit windows",
                     fitted_on="fit-colour windows of the checkerboard", transform=record,
                     evidence={**info, "max_strain": record["warp"]["fitted"]["max_strain"]}), info
