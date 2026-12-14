import hashlib

import numpy as np

EXPERIMENT = "V8"
PX_UM = 0.25
DAPI_UM = 64.0
HE_UM = 96.0
OFFSET_UM = 12.0
RING_PAD_UM = 3.0
RING_MIN_UM = 5.0
RING_MAX_UM = 10.0


def h64(*parts):
    return int.from_bytes(hashlib.sha256("|".join(map(str, parts)).encode()).digest()[:8], "big")


def seed_of(section):
    return h64(section, EXPERIMENT)


def n_px(width_um, px_um=PX_UM):
    return int(round(width_um / px_um))


def to3(A):
    A = np.asarray(A, float)
    return A if A.shape == (3, 3) else np.vstack([A, [0.0, 0.0, 1.0]])


def compose(outer, inner):
    return (to3(outer) @ to3(inner))[:2]


def invert(A):
    return np.linalg.inv(to3(A))[:2]


def apply(A, xy):
    A = np.asarray(A, float)
    xy = np.asarray(xy, float).reshape(-1, 2)
    return xy @ A[:, :2].T + A[:, 2]


def vendor_layer_um_to_native_px(G, xenium_um_per_px):
    Gi = np.linalg.inv(to3(G))
    return np.hstack([Gi[:2, :2] / xenium_um_per_px, Gi[:2, 2:3]])


def explorer_layer_um_to_image_um(vendor, he_um_per_px):
    return np.asarray(vendor, float) * he_um_per_px


def crop_to_layer(centre_um, width_um, px_um=PX_UM):
    n = n_px(width_um, px_um)
    c = np.asarray(centre_um, float)
    return np.array([[px_um, 0.0, c[0] - n * px_um / 2.0], [0.0, px_um, c[1] - n * px_um / 2.0]])


def dapi_affine(target_um):
    return crop_to_layer(target_um, DAPI_UM)


def he_affine(target_um, offset_um, vendor):
    return compose(vendor, crop_to_layer(np.asarray(target_um, float) + np.asarray(offset_um, float), HE_UM))


def ring_radius_um(area_um2):
    return float(np.clip(np.sqrt(max(area_um2, 0.0) / np.pi) + RING_PAD_UM, RING_MIN_UM, RING_MAX_UM))


def dapi_click_to_layer(dapi_aff, xy):
    return apply(dapi_aff, xy)


def he_click_to_image_um(he_aff, he_um_per_px, xy):
    return apply(he_aff, xy) * he_um_per_px
