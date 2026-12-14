import json

import numpy as np
from PIL import Image

from tissuetie import overlay
from tissuetie.export import explorer_matrix
from tissuetie.propose.supplied import explorer_candidates
from tissuetie.pyramid import PlainImage

HE_UM, XENIUM_UM = 0.75, 0.25


def test_the_explorer_matrix_is_in_the_pixel_edge_convention_on_both_images():
    identity = {"matrix": np.eye(3).tolist()}
    m = explorer_matrix(identity, HE_UM, XENIUM_UM)
    for i in range(12):
        he_centre = np.array([i + 0.5, 2.5, 1.0])
        xenium = m @ he_centre
        assert np.allclose(xenium[:2], [3 * i + 1.5, 7.5])
        assert int(np.floor(xenium[0])) == 3 * i + 1 and int(np.floor(xenium[1])) == 7


def test_a_lit_pixel_of_the_he_lands_on_the_lit_pixel_of_the_xenium_image_through_the_written_matrix():
    he, xenium = np.zeros((6, 6)), np.zeros((18, 18))
    he[2, 4] = 1.0
    xenium[7, 13] = 1.0
    m = explorer_matrix({"matrix": np.eye(3).tolist()}, HE_UM, XENIUM_UM)
    row, col = np.argwhere(he)[0]
    x, y = (m @ np.array([col + 0.5, row + 0.5, 1.0]))[:2]
    assert (int(np.floor(y)), int(np.floor(x))) == tuple(np.argwhere(xenium)[0])
    back = explorer_candidates(m, XENIUM_UM, HE_UM)[0].transform["matrix"]
    assert np.allclose(np.asarray(back)[:2, :2], np.eye(2)) and np.allclose(np.asarray(back)[:2, 2], 0, atol=1e-9)


def test_the_overlay_draws_a_point_at_the_centre_of_the_pixel_it_is_on(tmp_path):
    pyr = PlainImage(np.full((90, 120, 3), 235, np.uint8), 1.0)
    overlay.write_overlay(tmp_path / "o.jpg", pyr, {"matrix": np.eye(3).tolist()}, np.array([[50.5, 40.5]]))
    pic = np.asarray(Image.open(tmp_path / "o.jpg").convert("RGB")).astype(int)
    green = (pic[..., 1] > 170) & (pic[..., 0] < 120) & (pic[..., 2] < 170)
    rows, cols = np.nonzero(green)
    assert abs(cols.mean() - 50.0) < 0.25 and abs(rows.mean() - 40.0) < 0.25


def test_a_hires_image_reduced_edge_aligned_places_a_lit_block_at_its_edge_coordinate_through_the_reference():
    from tissuetie.propose.base import Reference

    scale, um_full = 0.0845, 0.27
    full = np.zeros((600, 700), np.float32)
    full[300:309, 400:409] = 255.0
    w, h = int(700 * scale), int(600 * scale)
    hires = np.asarray(Image.fromarray(full).resize((w, h), Image.Resampling.BOX, box=(0, 0, w / scale, h / scale)))
    reference = Reference(image=hires, um_per_px=um_full / scale, origin_um=(0.0, 0.0))
    rows, cols = np.nonzero(hires > 0.2 * hires.max())
    weight = hires[rows, cols]
    centre_px = np.array([(cols * weight).sum(), (rows * weight).sum()]) / weight.sum() + 0.5
    placed = np.asarray(reference.origin_um) + centre_px * reference.um_per_px
    truth = np.array([404.5, 304.5]) * um_full
    assert np.hypot(*(placed - truth)) < 0.25 * um_full / scale
    index_aligned = (centre_px - 0.5) * reference.um_per_px
    assert np.hypot(*(index_aligned - truth)) > 0.4 * um_full / scale
