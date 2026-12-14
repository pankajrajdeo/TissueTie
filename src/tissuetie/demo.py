"""Synthetic H&E-like sections and the molecular layers that go with them: the generators behind `tissuetie demo` and the
tests. Geometry is in micrometres, image frame."""

import json
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import tifffile
from scipy import ndimage

from .pyramid import build_pyramid, open_pyramid
from .tissue import POROUS, find_tissue


def _smooth_noise(rng, shape, sigma_px: float, scale: int = 8) -> np.ndarray:
    small = rng.standard_normal((shape[0] // scale + 2, shape[1] // scale + 2)).astype(np.float32)
    small = ndimage.gaussian_filter(small, sigma_px / scale)
    small /= small.std() or 1.0
    return ndimage.zoom(small, scale, order=1)[:shape[0], :shape[1]]


def _jittered(rng, x0, y0, x1, y1, spacing):
    gx, gy = np.meshgrid(np.arange(x0, x1, spacing), np.arange(y0, y1, spacing))
    pts = np.c_[gx.ravel(), gy.ravel()] + rng.uniform(-0.2, 0.2, (gx.size, 2)) * spacing
    return pts


def _section_image(rng, width, height, um, lesion, n_holes=10):
    """RGB image, tissue mask and cell positions (image µm) for one paired section."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32) * um
    cx, cy = width * um / 2, height * um / 2
    rx, ry = width * um * 0.42, height * um * 0.42
    edge = _smooth_noise(rng, (height, width), 30, scale=4)
    tissue = np.hypot((xx - cx) / rx, (yy - cy) / ry) + edge * 0.03 <= 1.0
    lx, ly, lr = lesion
    in_lesion = np.hypot(xx - lx, yy - ly) <= lr
    holes = np.zeros_like(tissue)
    for _ in range(n_holes):
        a, r = rng.uniform(0, 2 * np.pi), np.sqrt(rng.uniform(0, 0.6))
        hx, hy = cx + r * rx * np.cos(a), cy + r * ry * np.sin(a)
        if np.hypot(hx - lx, hy - ly) < lr + 30:
            continue
        holes |= np.hypot(xx - hx, yy - hy) <= rng.uniform(8, 15)
    tissue &= ~holes
    img = np.empty((height, width, 3), np.float32)
    img[:] = (244, 243, 241)
    img += rng.normal(0, 1.5, img.shape).astype(np.float32)
    fine = ndimage.gaussian_filter(rng.standard_normal((height, width)).astype(np.float32), 1.0) * 35
    pink = np.stack([228 + fine * 0.2, 140 + fine, 185 + fine * 0.5], axis=-1)
    purple = np.stack([175 + fine * 0.2, 110 + fine, 190 + fine * 0.5], axis=-1)
    img[tissue] = pink[tissue]
    les = tissue & in_lesion
    img[les] = purple[les]
    normal = _jittered(rng, 0, 0, width * um, height * um, 13.0)
    dense = _jittered(rng, lx - lr, ly - lr, lx + lr, ly + lr, 9.0)
    normal = normal[np.hypot(normal[:, 0] - lx, normal[:, 1] - ly) > lr + 4]
    dense = dense[np.hypot(dense[:, 0] - lx, dense[:, 1] - ly) <= lr]
    pts = np.vstack([normal, dense])
    px = np.floor(pts / um).astype(int)
    ok = (px[:, 0] >= 0) & (px[:, 0] < width) & (px[:, 1] >= 0) & (px[:, 1] < height)
    pts, px = pts[ok], px[ok]
    keep = tissue[px[:, 1], px[:, 0]]
    pts = pts[keep]
    seeds = np.zeros((height, width), bool)
    p = np.floor(pts / um).astype(int)
    seeds[p[:, 1], p[:, 0]] = True
    nuclei = ndimage.distance_transform_edt(~seeds) * um <= 2.5
    shade = rng.normal(0, 6, (height, width)).astype(np.float32)
    img[nuclei] = np.stack([95 + shade, 55 + shade, 140 + shade], axis=-1)[nuclei]
    centred = (p + 0.5) * um
    return np.clip(img, 0, 255).astype(np.uint8), tissue, centred


UM = 0.5
W, H = 1600, 1400


def affine(lin, t) -> np.ndarray:
    m = np.eye(3)
    m[:2, :2], m[:2, 2] = lin, t
    return m


def rot(deg: float) -> np.ndarray:
    t = np.deg2rad(deg)
    return np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]])


def make_slide(root, seed: int = 5, width: int = W, height: int = H, um: float = UM, lesion=None):
    rng = np.random.default_rng(seed)
    img, _, cells = _section_image(rng, width, height, um, lesion or (width * um * 0.4, height * um * 0.55, 90.0))
    raw = root / f"slide{seed}.tif"
    tifffile.imwrite(raw, img, photometric="rgb", resolution=(1e4 / um, 1e4 / um), resolutionunit="CENTIMETER")
    build_pyramid(raw, root / f"slide{seed}.ome.tiff", um_per_px_declared=um)
    pyr = open_pyramid(root / f"slide{seed}.ome.tiff")
    return {"pyr": pyr, "mask": find_tissue(pyr, POROUS), "cells": cells, "image": img, "um": um,
            "path": root / f"slide{seed}.ome.tiff"}


def render_reference(slide: dict, true: np.ndarray, ref_um: float = 2.0, grey: bool = False, invert: bool = False,
                     crop=None, smooth_warp=None, noise: float = 0.0, seed: int = 0):
    """The slide image resampled into the layer frame TRUE maps to the slide (layer µm -> image µm): returns the
    reference image and its origin in layer µm. CROP is (x0, y0, x1, y1) in image µm to keep; SMOOTH_WARP is
    (amplitude_um, wavelength_um) of a smooth displacement added to the layer-to-image map."""
    um, img = slide["um"], slide["image"]
    h, w = img.shape[:2]
    inv = np.linalg.inv(true)
    corners = np.array([[0, 0], [w * um, 0], [w * um, h * um], [0, h * um]])
    lc = corners @ inv[:2, :2].T + inv[:2, 2]
    lo, hi = lc.min(axis=0), lc.max(axis=0)
    shape = (int((hi[1] - lo[1]) / ref_um) + 1, int((hi[0] - lo[0]) / ref_um) + 1)
    a = np.diag([1 / um, 1 / um, 1]) @ true @ np.array([[ref_um, 0, lo[0]], [0, ref_um, lo[1]], [0, 0, 1]])
    shift = np.array([[1, 0, -0.5], [0, 1, -0.5], [0, 0, 1.0]]) @ a @ np.array([[1, 0, 0.5], [0, 1, 0.5], [0, 0, 1.0]])
    src = img
    if crop is not None:
        src = img.copy()
        keep = np.zeros(img.shape[:2], bool)
        x0, y0, x1, y1 = (int(v / um) for v in crop)
        keep[y0:y1, x0:x1] = True
        src[~keep] = (244, 243, 241)
    if smooth_warp is None:
        out = cv2.warpAffine(src, shift[:2], (shape[1], shape[0]), flags=cv2.INTER_AREA | cv2.WARP_INVERSE_MAP,
                             borderValue=(244, 243, 241))
    else:
        amp, wave = smooth_warp
        ys, xs = np.mgrid[0:shape[0], 0:shape[1]].astype(np.float32)
        px = shift[0, 0] * xs + shift[0, 1] * ys + shift[0, 2]
        py = shift[1, 0] * xs + shift[1, 1] * ys + shift[1, 2]
        dx = amp / um * np.sin(2 * np.pi * py * um / wave)
        dy = amp / um * np.cos(2 * np.pi * px * um / wave)
        out = cv2.remap(src, (px + dx).astype(np.float32), (py + dy).astype(np.float32), cv2.INTER_LINEAR,
                        borderValue=(244, 243, 241))
    if grey:
        out = cv2.cvtColor(out, cv2.COLOR_RGB2GRAY)
    if invert:
        out = 255 - out if grey else 255 - out
    if noise:
        rng = np.random.default_rng(seed)
        out = np.clip(out.astype(float) + rng.normal(0, noise, out.shape), 0, 255).astype(np.uint8)
    return out, tuple(float(v) for v in lo)


def spot_layer(slide: dict, true: np.ndarray, pitch: float = 100.0, in_tissue_only: bool = True, region=None):
    """A hexagonal lattice of spots (layer µm) over the tissue, as it would be recorded if TRUE maps layer to image."""
    um = slide["um"]
    h, w = slide["image"].shape[:2]
    inv = np.linalg.inv(true)
    pts = []
    for r, y in enumerate(np.arange(pitch, h * um - pitch, pitch * np.sqrt(3) / 2)):
        for x in np.arange(pitch + (r % 2) * pitch / 2, w * um - pitch, pitch):
            pts.append((x, y))
    pts = np.array(pts)
    if region is not None:
        x0, y0, x1, y1 = region
        pts = pts[(pts[:, 0] >= x0) & (pts[:, 0] < x1) & (pts[:, 1] >= y0) & (pts[:, 1] < y1)]
    if in_tissue_only:
        mask, mum = slide["mask"].mask, slide["mask"].um_per_px
        ij = np.floor(pts / mum).astype(int)
        ok = (ij[:, 0] < mask.shape[1]) & (ij[:, 1] < mask.shape[0])
        keep = np.zeros(len(pts), bool)
        keep[ok] = mask[ij[ok, 1], ij[ok, 0]]
        pts = pts[keep]
    return pts @ inv[:2, :2].T + inv[:2, 2]


def mirror(width_um: float) -> np.ndarray:
    return affine(np.diag([-1.0, 1.0]), (width_um, 0.0))


WIDTH, HEIGHT = 3600, 3000
SHIFT_UM = (900.0, 600.0)
FULL_UM = 0.5
HIRES_UM = 2.0
SLIDE, CELLS, SPOTS = "slide.ome.tiff", "cells", "visium"
NUCLEUS_RADIUS_UM = 1.5
CENTROID_JITTER_UM = 0.8


def _spot_files(folder: Path, spots_um: np.ndarray, reference: np.ndarray) -> None:
    spatial = folder / "spatial"
    spatial.mkdir(parents=True)
    row = np.round((spots_um[:, 1] - spots_um[:, 1].min()) / (100.0 * np.sqrt(3) / 2)).astype(int)
    col = np.round((spots_um[:, 0] - spots_um[:, 0].min()) / 50.0).astype(int)
    pd.DataFrame({"barcode": [f"DEMO{i:05d}-1" for i in range(len(spots_um))], "in_tissue": 1, "array_row": row,
                  "array_col": col, "pxl_row_in_fullres": spots_um[:, 1] / FULL_UM,
                  "pxl_col_in_fullres": spots_um[:, 0] / FULL_UM}).to_csv(spatial / "tissue_positions.csv", index=False)
    (spatial / "scalefactors_json.json").write_text(json.dumps({"spot_diameter_fullres": 55.0 / FULL_UM,
                                                                 "tissue_hires_scalef": FULL_UM / HIRES_UM}))
    cv2.imwrite(str(spatial / "tissue_hires_image.png"), cv2.cvtColor(reference, cv2.COLOR_RGB2BGR))


def _cell_files(folder: Path, nuclei_um: np.ndarray, seed: int) -> None:
    folder.mkdir(parents=True)
    ids = [f"demo-{i}" for i in range(len(nuclei_um))]
    rng = np.random.default_rng(seed)
    centres = nuclei_um + rng.normal(0, CENTROID_JITTER_UM, nuclei_um.shape)
    pd.DataFrame({"cell_id": ids, "x_centroid": centres[:, 0], "y_centroid": centres[:, 1]}).to_csv(folder / "cells.csv", index=False)
    corners = NUCLEUS_RADIUS_UM * np.array([[1, 0], [0, 1], [-1, 0], [0, -1]])
    vertices = (nuclei_um[:, None, :] + corners[None]).reshape(-1, 2)
    pd.DataFrame({"cell_id": np.repeat(ids, 4), "vertex_x": vertices[:, 0], "vertex_y": vertices[:, 1]}).to_csv(
        folder / "nucleus_boundaries.csv", index=False)


def write_demo(folder, seed: int = 5, width: int = WIDTH, height: int = HEIGHT) -> dict:
    """Writes a synthetic H&E slide (OME-TIFF with its pixel size), a Xenium-style cell folder with nucleus positions and a
    Space Ranger style spot folder with its own image into FOLDER, which must be new or empty."""
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"{folder} is not empty. Give a new or empty folder for the sample.")
    folder.mkdir(parents=True, exist_ok=True)
    true = mirror(width * UM)
    with tempfile.TemporaryDirectory() as work:
        slide = make_slide(Path(work), seed=seed, width=width, height=height)
        reference, _ = render_reference(slide, true, ref_um=HIRES_UM)
        spots = spot_layer(slide, true)
        nuclei = np.asarray(slide["cells"], float) + np.array(SHIFT_UM)
        slide["pyr"].close()
        shutil.copy(slide["path"], folder / SLIDE)
    _spot_files(folder / SPOTS, spots, reference)
    _cell_files(folder / CELLS, nuclei, seed)
    return {"slide": folder / SLIDE, "cells": folder / CELLS, "spots": folder / SPOTS, "n_spots": int(len(spots)),
            "n_cells": int(len(nuclei)), "megabytes": sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) / 1e6}
