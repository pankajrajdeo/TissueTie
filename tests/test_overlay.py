import json
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import pytest
from PIL import Image

from synthetic_registration import UM, W, make_slide, mirror, render_reference, spot_layer
from tissuetie import overlay
from tissuetie.cli import main
from tissuetie.pyramid import PlainImage


def _he(width=3000, height=2400, seed=0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = np.full((height, width, 3), (236, 198, 218), np.uint8)
    yy, xx = np.mgrid[0:height, 0:width]
    img[((xx - width / 2) ** 2 / (width * 0.4) ** 2 + (yy - height / 2) ** 2 / (height * 0.4) ** 2) > 1] = 255
    img[(rng.random((height, width)) > 0.97)] = (146, 96, 160)
    return img


def _luminance(rgb) -> float:
    c = np.asarray(rgb, float) / 255.0
    c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return float(c @ [0.2126, 0.7152, 0.0722])


def _contrast(a, b) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_the_point_colour_with_its_outline_has_real_contrast_on_he_colours():
    for name, background in (("white", (255, 255, 255)), ("pink", (236, 198, 218)), ("purple", (146, 96, 160)),
                             ("dark nucleus", (70, 40, 110))):
        best = max(_contrast(overlay.FILL, background), _contrast(overlay.OUTLINE, background))
        assert best >= 3.0, (name, best)
        assert _contrast(overlay.OUTLINE, overlay.FILL) >= 3.0


def test_a_layer_of_fifty_thousand_points_is_a_seeded_sample_of_twenty_thousand_on_a_small_jpeg(tmp_path):
    pyr = PlainImage(_he(), UM)
    xy = np.random.default_rng(1).random((50000, 2)) * [3000 * UM, 2400 * UM]
    record = {"matrix": np.eye(3).tolist()}
    first = overlay.write_overlay(tmp_path / "a" / "overlay.jpg", pyr, record, xy, seed=3)
    again = overlay.write_overlay(tmp_path / "b.jpg", pyr, record, xy, seed=3)
    other = overlay.write_overlay(tmp_path / "c.jpg", pyr, record, xy, seed=4)
    assert first["points_total"] == 50000 and first["points_drawn"] <= 20000 and first["points_sampled"]
    assert max(first["width"], first["height"]) <= 2000 and first["bytes"] < 2_000_000
    with Image.open(tmp_path / "a" / "overlay.jpg") as img:
        assert img.format == "JPEG" and max(img.size) <= 2000
    assert (tmp_path / "a" / "overlay.jpg").read_bytes() == (tmp_path / "b.jpg").read_bytes()
    assert (tmp_path / "a" / "overlay.jpg").read_bytes() != (tmp_path / "c.jpg").read_bytes()
    assert again["points_drawn"] == first["points_drawn"] and other["points_total"] == 50000


def test_every_point_of_a_small_layer_is_drawn_in_the_point_colour_where_the_transform_puts_it(tmp_path):
    pyr = PlainImage(_he(1000, 800), 1.0)
    xy = np.array([[100.0, 100.0], [500.0, 300.0], [900.0, 700.0]])
    shift = {"matrix": [[1, 0, 40.0], [0, 1, 20.0], [0, 0, 1]]}
    info = overlay.write_overlay(tmp_path / "o.jpg", pyr, shift, xy)
    assert info["points_drawn"] == 3 and not info["points_sampled"] and info["background"] == "image"
    pic = np.asarray(Image.open(tmp_path / "o.jpg").convert("RGB")).astype(int)
    for x, y in xy + [40, 20]:
        centre = pic[int(y) - 1:int(y) + 2, int(x) - 1:int(x) + 2].reshape(-1, 3).mean(axis=0)
        assert centre[1] > 200 and centre[0] < 90 and centre[2] < 160
    assert info["width"] == 1000


def test_without_display_the_picture_shows_the_tissue_mask_and_never_the_image(tmp_path):
    img = np.full((600, 800, 3), (10, 20, 250), np.uint8)
    img[100:500, 150:650] = (200, 120, 190)
    pyr = PlainImage(img, 2.0)
    xy = np.array([[600.0, 600.0], [1000.0, 800.0]])
    info = overlay.write_overlay(tmp_path / "o.jpg", pyr, {"matrix": np.eye(3).tolist()}, xy, display=False)
    assert info["background"] == "tissue mask"
    pic = np.asarray(Image.open(tmp_path / "o.jpg").convert("RGB")).astype(int)
    blue = (pic[..., 2] > 180) & (pic[..., 0] < 70) & (pic[..., 1] < 70)
    assert not blue.any()
    colourful = (pic.max(axis=2) - pic.min(axis=2)) > 40
    assert (pic[colourful][:, 1] >= pic[colourful].max(axis=1) - 15).all()


def test_the_display_policy_is_read_from_the_project(tmp_path):
    assert overlay.display_allowed(tmp_path)
    (tmp_path / "project.json").write_text(json.dumps({"display_images": False}))
    assert not overlay.display_allowed(tmp_path)


@pytest.fixture(scope="module")
def slide(tmp_path_factory):
    s = make_slide(tmp_path_factory.mktemp("overlay"))
    yield s
    s["pyr"].close()


def _inputs(slide, tmp_path):
    true = mirror(W * UM)
    ref, _ = render_reference(slide, true)
    xy = spot_layer(slide, true)
    table = tmp_path / "spots.csv"
    pd.DataFrame({"x": xy[:, 0], "y": xy[:, 1]}).to_csv(table, index=False)
    cv2.imwrite(str(tmp_path / "ref.png"), cv2.cvtColor(ref, cv2.COLOR_RGB2BGR))
    return ["align", str(table), "--image", str(slide["path"]), "--reference", str(tmp_path / "ref.png"),
            "--reference-um-per-px", "2.0", "--unit", "spots", "--section", "S1"]


def test_align_writes_one_overlay_per_section_by_default_and_no_overlay_turns_it_off(slide, tmp_path):
    args = _inputs(slide, tmp_path)
    assert main([*args, "--out", str(tmp_path / "project")]) == 0
    picture = tmp_path / "project" / "sections" / "S1" / "layer" / "overlay.jpg"
    assert picture.is_file() and picture.stat().st_size < 2_000_000
    with Image.open(picture) as img:
        assert max(img.size) <= 2000
    assert main([*args, "--no-overlay", "--out", str(tmp_path / "quiet")]) == 0
    assert not list((tmp_path / "quiet").rglob("overlay.jpg"))


def test_align_draws_on_the_tissue_mask_when_the_project_forbids_showing_images(slide, tmp_path):
    out = tmp_path / "project"
    out.mkdir()
    (out / "project.json").write_text(json.dumps({"name": "p", "pairs": [], "display_images": False}))
    assert main([*_inputs(slide, tmp_path), "--out", str(out)]) == 0
    pic = np.asarray(Image.open(out / "sections" / "S1" / "layer" / "overlay.jpg").convert("RGB")).astype(int)
    colourful = (pic.max(axis=2) - pic.min(axis=2)) > 40
    assert colourful.any() and (pic[colourful][:, 1] >= pic[colourful].max(axis=1) - 15).all()
