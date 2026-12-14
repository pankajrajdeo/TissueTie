import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .pyramid import Pyramid
from .tissue import POROUS, find_tissue
from .transforms import apply_transform

LONG_SIDE = 2000
MAX_POINTS = 20000
MAX_BYTES = 2_000_000
FILL = (0, 255, 100)
OUTLINE = (20, 20, 20)
MASK_TISSUE, MASK_BACKGROUND = 205, 245
QUALITIES = (90, 80, 70, 60, 50, 40)
FILE_NAME = "overlay.jpg"


def display_allowed(project_root) -> bool:
    try:
        return bool(json.loads((Path(project_root) / "project.json").read_text()).get("display_images", True))
    except (OSError, ValueError):
        return True


def _background(pyr: Pyramid, um: float, display: bool) -> tuple[np.ndarray, str]:
    if display:
        img = np.asarray(pyr.at_resolution(um))
        return (np.repeat(img[..., None], 3, axis=2) if img.ndim == 2 else img[..., :3]), "image"
    w = max(1, int(np.ceil(pyr.width * pyr.um_per_px / um)))
    h = max(1, int(np.ceil(pyr.height * pyr.um_per_px / um)))
    mask = find_tissue(pyr, POROUS).mask
    small = np.asarray(Image.fromarray(mask.astype(np.uint8) * 255).resize((w, h), Image.Resampling.NEAREST)) > 0
    return np.where(small[..., None], MASK_TISSUE, MASK_BACKGROUND).astype(np.uint8).repeat(3, axis=2), "tissue mask"


def _jpeg(img: Image.Image, path: Path) -> int:
    for quality in QUALITIES:
        img.save(path, "JPEG", quality=quality, optimize=True)
        if path.stat().st_size < MAX_BYTES:
            break
    return path.stat().st_size


def write_overlay(path, pyr: Pyramid, record, xy_um, *, display: bool = True, seed: int = 0) -> dict:
    """One picture of the layer's points under RECORD over the image (or, when DISPLAY is false, over the tissue mask and never
    the image): at most MAX_POINTS points, a seeded sample when the layer has more, on a copy whose long side is at most
    LONG_SIDE pixels, saved as a JPEG under MAX_BYTES."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    um = max(pyr.um_per_px, max(pyr.width, pyr.height) * pyr.um_per_px / LONG_SIDE)
    arr, shown = _background(pyr, um, display)
    img = Image.fromarray(arr)
    if max(img.size) > LONG_SIDE:
        img.thumbnail((LONG_SIDE, LONG_SIDE), Image.Resampling.BOX)
    xy = np.asarray(xy_um, float).reshape(-1, 2)
    total = len(xy)
    if total > MAX_POINTS:
        xy = xy[np.random.default_rng(seed).choice(total, MAX_POINTS, replace=False)]
    px = apply_transform(record, xy) / um
    r = 3 if len(px) <= 2000 else 2
    inside = (px[:, 0] >= -r) & (px[:, 0] < img.width + r) & (px[:, 1] >= -r) & (px[:, 1] < img.height + r)
    draw = ImageDraw.Draw(img)
    for x, y in px[inside]:
        draw.ellipse((x - r, y - r, x + r, y + r), fill=FILL, outline=OUTLINE, width=1)
    size = _jpeg(img, path)
    return {"path": str(path), "points_total": int(total), "points_drawn": int(inside.sum()), "points_sampled": total > MAX_POINTS,
            "width": img.width, "height": img.height, "bytes": int(size), "background": shown}
