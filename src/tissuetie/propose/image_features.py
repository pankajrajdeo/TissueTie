import importlib.util
import dataclasses
from dataclasses import dataclass, field

import numpy as np

from .. import cost
from ..stain import hed
from ..pyramid import Pyramid
from ..tissue import PADDING
from .base import FLUORESCENCE, Candidate, Reference
from .geometry import DIHEDRAL
from .nucleus_density import FIT, WINDOW_UM

WORK_FLOOR_UM = 4.0
MIN_WORK_PX = 1000
WORK_MAX_PX = 3200
MAX_WORK_PIXELS = 2.5e6
SEARCH_MAX_PX = 1200
SIFT_FEATURES = 12000
SIFT_CONTRAST = 0.02
RATIO = 0.8
RANSAC_PX = 3.0
MIN_INLIERS = 30
MIN_SEARCH_INLIERS = 12
RANSAC_ITERATIONS = 10000
RANSAC_CONFIDENCE = 0.9999
TIE_SHARE = 0.9
SIZE_LADDER = tuple(1.4 ** k for k in range(-3, 10))
SIZE_ORIENTATIONS = ("identity", "flip_x")


def available() -> bool:
    return importlib.util.find_spec("cv2") is not None


@dataclass
class Matches:
    """SIFT matches between a reference image and the H&E, as points in micrometres: LAYER_UM in the layer's frame, IMAGE_UM
    in the H&E pyramid's frame. A match belongs to the checkerboard colour of the H&E window it lies in."""

    layer_um: np.ndarray
    image_um: np.ndarray
    orientation: str
    scale: float
    polarity: str
    work_um: float
    tried: list = field(default_factory=list)
    n_keypoints: dict = field(default_factory=dict)
    ambiguity: dict = field(default_factory=dict)
    reference_um_per_px: float | None = None

    @property
    def colour(self) -> np.ndarray:
        w = np.floor(self.image_um / WINDOW_UM).astype(int)
        return (w.sum(axis=1) % 2).astype(int)

    @property
    def window(self) -> np.ndarray:
        return np.floor(self.image_um / WINDOW_UM).astype(int)

    def part(self, colour: int) -> "Matches":
        k = self.colour == colour
        return Matches(self.layer_um[k], self.image_um[k], self.orientation, self.scale, self.polarity, self.work_um,
                       self.tried, self.n_keypoints, self.ambiguity)

    def describe(self) -> dict:
        return {"n_matches": int(len(self.layer_um)), "orientation": self.orientation, "scale": self.scale,
                "polarity": self.polarity, "work_um_per_px": round(self.work_um, 3), "n_keypoints": self.n_keypoints,
                "orientation_ambiguity": self.ambiguity, "tried": self.tried,
                **({"reference_um_per_px_from_match": round(self.reference_um_per_px, 5)} if self.reference_um_per_px else {})}


def _grey(img: np.ndarray) -> np.ndarray:
    import cv2

    return img if img.ndim == 2 else cv2.cvtColor(img[..., :3], cv2.COLOR_RGB2GRAY)


def _normalise(g: np.ndarray) -> np.ndarray:
    import cv2

    g = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(g)
    return cv2.GaussianBlur(g, (0, 0), 1.0)


HAEMATOXYLIN_BAND = 256


def haematoxylin(rgb: np.ndarray) -> np.ndarray:
    h = np.empty(rgb.shape[:2], np.float32)
    for y in range(0, rgb.shape[0], HAEMATOXYLIN_BAND):
        h[y:y + HAEMATOXYLIN_BAND] = hed(rgb[y:y + HAEMATOXYLIN_BAND])[..., 0]
    valid = rgb.max(axis=-1) > PADDING
    top = float(np.percentile(h[valid], 99.5)) if valid.any() else 1.0
    h = np.where(valid, h, 0.0)
    return (np.clip(h / max(top, 1e-6), 0, 1) * 255).astype(np.uint8)


def prepare_he(rgb: np.ndarray, kind: str) -> np.ndarray:
    return _normalise(haematoxylin(rgb) if kind == FLUORESCENCE else _grey(rgb))


def prepare_reference(img: np.ndarray, kind: str, invert: bool = False) -> np.ndarray:
    g = _grey(img)
    return _normalise(255 - g if invert else g)


def _orient(img: np.ndarray, name: str) -> tuple[np.ndarray, np.ndarray]:
    """IMG under the dihedral operation NAME, and the 2x3 affine taking original pixel (x, y) to the new image."""
    import cv2

    h, w = img.shape[:2]
    d = np.asarray(DIHEDRAL[name], float)
    corners = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], float) @ d.T
    lo = corners.min(axis=0)
    size = (int(round(corners[:, 0].max() - lo[0])) + 1, int(round(corners[:, 1].max() - lo[1])) + 1)
    a = np.c_[d, -lo]
    return cv2.warpAffine(img, a, size, flags=cv2.INTER_LINEAR), a


def _resized(img: np.ndarray, factor: float) -> np.ndarray:
    import cv2

    if abs(factor - 1) < 1e-6:
        return img
    size = (max(1, int(round(img.shape[1] * factor))), max(1, int(round(img.shape[0] * factor))))
    return cv2.resize(img, size, interpolation=cv2.INTER_AREA if factor < 1 else cv2.INTER_LINEAR)


def _detect(g: np.ndarray):
    import cv2

    return cv2.SIFT_create(nfeatures=SIFT_FEATURES, contrastThreshold=SIFT_CONTRAST, enable_precise_upscale=True).detectAndCompute(g, None)


def _ratio_match(a, b) -> tuple[np.ndarray, np.ndarray]:
    import cv2

    (ka, da), (kb, db) = a, b
    if da is None or db is None or len(ka) < 10 or len(kb) < 10:
        return np.zeros((0, 2)), np.zeros((0, 2))
    good = [p[0] for p in cv2.BFMatcher(cv2.NORM_L2).knnMatch(da, db, k=2)
            if len(p) == 2 and p[0].distance < RATIO * p[1].distance]
    if not good:
        return np.zeros((0, 2)), np.zeros((0, 2))
    return (np.float32([ka[m.queryIdx].pt for m in good]).astype(float),
            np.float32([kb[m.trainIdx].pt for m in good]).astype(float))


def _he_view(pyr: Pyramid, roi: tuple, work_um: float) -> tuple[np.ndarray, tuple]:
    x0, y0, w, h = roi
    size = (max(1, int(round(w / work_um))), max(1, int(round(h / work_um))))
    return pyr.read_um(x0, y0, w, h, size[0], size[1]), (x0, y0, w / size[0], h / size[1])


def _ransac(src: np.ndarray, dst: np.ndarray, kind: str, threshold_um: float, seed: int = 0):
    import cv2

    if len(src) < 6:
        return None, np.zeros(len(src), bool)
    cv2.setRNGSeed(seed)
    c = src.mean(axis=0), dst.mean(axis=0)
    s, d = (src - c[0]).astype(np.float32), (dst - c[1]).astype(np.float32)
    fit = cv2.estimateAffinePartial2D if kind == "similarity" else cv2.estimateAffine2D
    m, inl = fit(s, d, method=cv2.RANSAC, ransacReprojThreshold=threshold_um, maxIters=RANSAC_ITERATIONS,
                 confidence=RANSAC_CONFIDENCE, refineIters=50)
    if m is None:
        return None, np.zeros(len(src), bool)
    full = np.eye(3)
    full[:2, :2] = m[:, :2]
    full[:2, 2] = m[:, 2] + c[1] - m[:, :2] @ c[0]
    return full, inl.ravel().astype(bool)


def _one(prepared: np.ndarray, ref: Reference, factor: float, name: str, he_desc, he_origin: tuple):
    """Matches of the reference, resized by FACTOR and turned to the orientation NAME, against the prepared H&E."""
    oriented, a = _orient(prepared, name)
    pa, pb = _ratio_match(_detect(oriented), he_desc)
    if len(pa) == 0:
        return np.zeros((0, 2)), np.zeros((0, 2))
    shown = np.array([prepared.shape[1] / ref.image.shape[1], prepared.shape[0] / ref.image.shape[0]])
    orig_px = _reference_edge_px(pa, a, shown)
    x0, y0, sx, sy = he_origin
    return np.asarray(ref.origin_um) + orig_px * ref.um_per_px, np.c_[x0 + (pb[:, 0] + 0.5) * sx, y0 + (pb[:, 1] + 0.5) * sy]


def _reference_edge_px(points: np.ndarray, a: np.ndarray, shown: np.ndarray) -> np.ndarray:
    """Keypoints (pixel-index coordinates) of an image turned by the affine A through warpAffine, as edge coordinates in
    the reference at full size: A is undone on the index, half a pixel makes it an edge coordinate, and the resize is
    undone with the factor the resize used on each axis."""
    back = np.linalg.inv(np.vstack([a, [0, 0, 1]]))
    return ((np.c_[points, np.ones(len(points))] @ back.T)[:, :2] + 0.5) / shown



def _count_inliers(layer: np.ndarray, image: np.ndarray, work_um: float, name: str) -> int:
    fit = ((np.floor(image / WINDOW_UM).astype(int)).sum(axis=1) % 2) == FIT
    if fit.sum() < 6:
        return 0
    turned = layer[fit] @ np.asarray(DIHEDRAL[name], float).T
    return int(_ransac(turned, image[fit], "similarity", RANSAC_PX * work_um)[1].sum())


def _ambiguity(found: list, top: int) -> dict:
    """How near the best hypothesis is to the others. A turn changes nothing a similarity cannot absorb, so the hypotheses
    that differ only by a turn are one: each mirror, scale and polarity counts once, at its best turn."""
    if not found or not top:
        return {"ratio_second_to_best": 0.0, "tie_share": TIE_SHARE, "tied": 0, "tried": len(found)}
    classes = {}
    for f in found:
        key = (bool(np.linalg.det(np.asarray(DIHEDRAL[f[1]], float)) < 0), f[2], f[3])
        classes[key] = max(classes.get(key, 0), f[0])
    ordered = sorted(classes.values(), reverse=True)
    return {"ratio_second_to_best": round(ordered[1] / top, 3) if len(ordered) > 1 else 0.0, "tie_share": TIE_SHARE,
            "tied": int(sum(v >= TIE_SHARE * top for v in ordered)), "tried": len(found)}


def match(reference: Reference, pyr: Pyramid, *, roi: tuple | None = None, scales=(1.0,)) -> Matches | None:
    """SIFT matches between REFERENCE (a registered-by-frame image in the layer's own µm) and the H&E, in the eight
    dihedral orientations of the reference, each at each scale hypothesis (and, for a fluorescence reference, both
    polarities), at a coarse resolution first. The best orientation, chosen on the matches that lie in the fit colour of
    the window checkerboard, is matched again at the working resolution, which is the coarser of the reference's pixel
    size, WORK_FLOOR_UM (never coarser than leaves MIN_WORK_PX pixels on the long side) and the H&E extent over WORK_MAX_PX. None when no orientation reaches MIN_SEARCH_INLIERS."""
    extent = (0.0, 0.0, pyr.width * pyr.um_per_px, pyr.height * pyr.um_per_px)
    roi = roi or extent
    long_side = max(roi[2], roi[3])
    estimate = reference.size_estimated
    if estimate:
        reference = dataclasses.replace(reference, um_per_px=long_side / max(reference.image.shape[:2]))
        scales = SIZE_LADDER
    work_um = max(reference.um_per_px, min(WORK_FLOOR_UM, long_side / MIN_WORK_PX), long_side / WORK_MAX_PX,
                  float(np.sqrt(roi[2] * roi[3] / MAX_WORK_PIXELS)))
    coarse_um = max(work_um, long_side / SEARCH_MAX_PX)
    kind = reference.kind
    polarities = (False, True) if kind == FLUORESCENCE else (False,)

    def stage(res_um: float, names, scale_list, pol_list):
        he_rgb, he_origin = _he_view(pyr, roi, res_um)
        he_desc = _detect(prepare_he(he_rgb, kind))
        tried, found = [], []
        for s in scale_list:
            factor = reference.um_per_px * s / res_um
            small = _resized(reference.image, factor)
            for invert in pol_list:
                prepared = prepare_reference(small, kind, invert)
                for name in names:
                    layer, image = _one(prepared, reference, factor, name, he_desc, he_origin)
                    inl = _count_inliers(layer, image, res_um, name)
                    tried.append({"orientation": name, "scale": s, "polarity": "inverted" if invert else "as given",
                                  "matches": int(len(layer)), "inliers": inl})
                    found.append((inl, name, s, invert, layer, image))
        top = max((f[0] for f in found), default=0)
        best = next((f for f in found if f[0] >= TIE_SHARE * top), None)
        return best, tried, len(he_desc[0]), _ambiguity(found, top)

    with cost.stage("feature_match_coarse"):
        best, tried, n_he, ambiguity = stage(coarse_um, list(SIZE_ORIENTATIONS) if estimate else list(DIHEDRAL), tuple(scales), polarities)
    if best is None or best[0] < MIN_SEARCH_INLIERS:
        return None
    _, name, s, invert, layer, image = best
    if coarse_um != work_um:
        with cost.stage("feature_match_fine"):
            best2, tried2, n_he, _ = stage(work_um, [name], (s,), (invert,))
        tried = tried + [{**t, "stage": "working"} for t in tried2]
        _, name, s, invert, layer, image = best2
    size = None
    if estimate:
        turned = layer @ np.asarray(DIHEDRAL[name], float).T
        fit = ((np.floor(image / WINDOW_UM).astype(int)).sum(axis=1) % 2) == FIT
        m, inl = _ransac(turned[fit], image[fit], "similarity", RANSAC_PX * work_um)
        if m is None or inl.sum() < MIN_SEARCH_INLIERS:
            return None
        sigma = float(np.sqrt(abs(np.linalg.det(m[:2, :2]))))
        origin = np.asarray(reference.origin_um, float)
        layer = origin + (layer - origin) * sigma
        size = reference.um_per_px * sigma
    return Matches(layer, image, name, s, "inverted" if invert else "as given", work_um, tried,
                   {"he": int(n_he), "matches": int(len(layer))}, ambiguity, size)


def fit_candidates(matches: Matches, seed: int = 0) -> list[Candidate]:
    """A RANSAC similarity and a RANSAC affine, each fitted on the matches of the fit colour only."""
    fit = matches.part(FIT)
    turn = np.eye(3)
    turn[:2, :2] = np.asarray(DIHEDRAL[matches.orientation], float)
    turned = fit.layer_um @ turn[:2, :2].T
    out = []
    for kind in ("similarity", "affine"):
        m, inl = _ransac(turned, fit.image_um, kind, RANSAC_PX * matches.work_um, seed)
        if m is None or inl.sum() < MIN_INLIERS:
            continue
        m = m @ turn
        err = np.hypot(*(fit.layer_um[inl] @ m[:2, :2].T + m[:2, 2] - fit.image_um[inl]).T)
        lin = m[:2, :2]
        out.append(Candidate(
            name=f"features.{kind}", proposer="image_features", family="features",
            method=f"SIFT matches, ratio {RATIO}, RANSAC {kind}", transform={"matrix": m.round(8).tolist()},
            fitted_on=f"{int(inl.sum())} of {len(fit.layer_um)} matches in the fit windows",
            evidence={"n_matches": int(len(matches.layer_um)), "n_fit_matches": int(len(fit.layer_um)),
                      "n_inliers": int(inl.sum()), "inlier_ratio": round(float(inl.mean()), 4),
                      "fit_residual_median_um": round(float(np.median(err)), 3),
                      "fit_residual_p90_um": round(float(np.percentile(err, 90)), 3),
                      "scale": round(float(np.sqrt(abs(np.linalg.det(lin)))), 6),
                      "rotation_deg": round(float(np.degrees(np.arctan2(lin[1, 0], lin[0, 0]))), 3),
                      "orientation": matches.orientation, "scale_hypothesis": matches.scale,
                      "polarity": matches.polarity, "work_um_per_px": round(matches.work_um, 3)}))
    return out
