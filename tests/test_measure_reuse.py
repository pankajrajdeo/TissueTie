import numpy as np
import pytest

from tissuetie import align, cost, offsets
from tissuetie.align import measure, tissue_windows, window_records
from tissuetie.propose.nucleus_density import FIT, SELECT, _correlation
from tissuetie.pyramid import PlainImage
from tissuetie.settings import Settings
from tissuetie.tissue import POROUS, find_tissue
from synthetic_histology import _section_image

UM = 0.5


@pytest.fixture(scope="module")
def slide():
    rng = np.random.default_rng(6)
    img, _, cells = _section_image(rng, 2600, 2400, UM, (2600 * UM * 0.4, 2400 * UM * 0.55, 90.0))
    pyr = PlainImage(img, UM)
    return {"pyr": pyr, "mask": find_tissue(pyr, POROUS), "cells": cells}


@pytest.fixture(autouse=True)
def empty_caches():
    align._MEASURES.clear()
    align._RECORDS.clear()
    cost.reset()
    yield


def _layer(cells, shift=0.0, seed=1):
    rng = np.random.default_rng(seed)
    nuclei = cells + rng.normal(0, 0.6, cells.shape) + shift
    return nuclei + rng.normal(0, 2.0, nuclei.shape), nuclei


def _calls(slide, xy, nuclei, **kw):
    return measure(slide["pyr"], xy, nuclei, slide["mask"], pairing="same_section", unit="cells", settings=Settings(),
                   outline=False, **kw)


def _hits(name):
    return next((r["calls"] for r in cost.stages() if r["stage"] == name), 0)


def _windows(tile):
    return [tuple(w) for w in tile]


def _tiles(rng, n_windows=4, n=60, shift=(3.0, -2.0), noise=0.4):
    out = []
    for k in range(n_windows):
        nuc = rng.uniform(0, 160, (n, 2))
        out.append((nuc, nuc - np.asarray(shift) + rng.normal(0, noise, nuc.shape), 160.0 * k, 0.0))
    return out


def test_a_prebuilt_tile_matches_exactly_the_pairs_the_untreed_function_finds_at_every_shift():
    rng = np.random.default_rng(0)
    for nuc, pts, _, _ in _tiles(rng):
        tile = offsets.Tile(nuc, pts)
        for shift in ([0.0, 0.0], [3.0, -2.0], [-7.5, 11.0], [20.0, 20.0]):
            i, j = tile.match(np.array(shift), 8.0)
            i0, j0 = offsets.match(nuc, pts + np.array(shift), 8.0)
            assert sorted(zip(i.tolist(), j.tolist())) == sorted(zip(i0.tolist(), j0.tolist()))


def test_a_window_the_agreement_rule_rejects_early_is_rejected_by_the_full_rule_too():
    rng = np.random.default_rng(1)
    for trial in range(30):
        shift = rng.uniform(-6, 6, 2)
        tiles = [offsets.Tile(t[0], t[1]) for t in _tiles(rng, n_windows=3, shift=shift, noise=rng.uniform(0.2, 2.5))]
        for guess in (shift, shift + rng.uniform(-5, 5, 2), rng.uniform(-20, 20, 2)):
            for gate in (2.0, 4.0, 8.0):
                quick = offsets._agreement(tiles, guess, gate, offsets.SEARCH_UM)
                full = offsets._agreement(tiles, guess, gate, offsets.SEARCH_UM, full=True)
                assert quick["ok"] == full["ok"]
                assert quick["matched"] == full["matched"]


def test_the_correlation_over_a_few_lags_equals_the_one_read_off_the_shifted_full_correlation():
    rng = np.random.default_rng(2)
    for shape in ((240, 240), (241, 239)):
        a, b = rng.random(shape).astype(np.float32), rng.random(shape).astype(np.float32)
        cc = np.fft.fftshift(np.fft.irfft2(np.fft.rfft2(a - a.mean()) * np.conj(np.fft.rfft2(b - b.mean())), s=shape))
        cy, cx = shape[0] // 2, shape[1] // 2
        want = cc[cy - 40:cy + 41, cx - 40:cx + 41]
        got = _correlation(a, b, 40)
        assert got.shape == want.shape
        assert np.allclose(got, want, atol=1e-3 * np.abs(want).max())
        assert np.unravel_index(got.argmax(), got.shape) == np.unravel_index(want.argmax(), want.shape)


def test_the_same_transform_measured_twice_is_read_from_the_cache_and_the_copy_can_be_changed_freely(slide):
    xy, nuclei = _layer(slide["cells"])
    first = _calls(slide, xy, nuclei, part=SELECT, settle=True)
    assert _hits("measure_cache_hit") == 0
    second = _calls(slide, xy, nuclei, part=SELECT, settle=True)
    assert _hits("measure_cache_hit") == 1
    assert second is not first and second["tier"] == first["tier"] and second["residual_p90_um"] == first["residual_p90_um"]
    second["measurement"]["registration_error_um"]["p90"] = -1.0
    third = _calls(slide, xy, nuclei, part=SELECT, settle=True)
    assert third["measurement"]["registration_error_um"]["p90"] == first["measurement"]["registration_error_um"]["p90"]


def test_a_transform_that_differs_a_little_or_a_part_or_a_setting_that_differs_is_measured_again(slide):
    xy, nuclei = _layer(slide["cells"])
    _calls(slide, xy, nuclei, part=SELECT)
    _calls(slide, xy + 0.01, nuclei + 0.01, part=SELECT)
    _calls(slide, xy, nuclei, part=FIT)
    _calls(slide, xy, nuclei, part=SELECT, settle=True)
    _calls(slide, xy, nuclei, part=SELECT, seed=5)
    assert _hits("measure_cache_hit") == 0


def test_a_report_measure_reads_the_select_and_fit_windows_from_what_a_select_and_a_fit_measure_already_made(slide):
    xy, nuclei = _layer(slide["cells"])
    _calls(slide, xy, nuclei, part=SELECT, settle=True)
    _calls(slide, xy, nuclei, part=FIT, keep_records=True)
    before = _hits("window_records_cache_hit")
    _calls(slide, xy, nuclei, part=align.REPORT, settle=True)
    assert _hits("window_records_cache_hit") - before == 2


def test_window_records_made_with_the_comparison_serve_a_call_without_it_and_not_the_other_way(slide):
    wins = tissue_windows(slide["mask"], SELECT)
    _, nuclei = _layer(slide["cells"])
    with_comparison = window_records(slide["pyr"], nuclei, wins, comparison=True)
    assert window_records(slide["pyr"], nuclei, wins) is with_comparison
    align._RECORDS.clear()
    without = window_records(slide["pyr"], nuclei, wins)
    assert window_records(slide["pyr"], nuclei, wins, comparison=True) is not without


def test_the_records_read_from_the_cache_are_the_ones_a_fresh_read_gives(slide):
    wins = tissue_windows(slide["mask"], SELECT)
    _, nuclei = _layer(slide["cells"], shift=np.array([4.0, -3.0]))
    first = window_records(slide["pyr"], nuclei, wins)
    align._RECORDS.clear()
    fresh = window_records(slide["pyr"], nuclei, wins)
    assert first is not fresh
    assert np.array_equal(first["state"], fresh["state"])
    assert np.allclose(first["offset"], fresh["offset"], equal_nan=True)
    assert first["method"] == fresh["method"]


def test_a_measure_does_not_read_the_cell_layer_when_the_nucleus_layer_is_measured_unless_asked(slide):
    xy, nuclei = _layer(slide["cells"])
    r = _calls(slide, xy, nuclei, part=SELECT)
    assert r["nucleus"]["measured"] and r["cells"] is None
    assert _calls(slide, xy, nuclei, part=SELECT, cell_layer=True)["cells"] is not None


@pytest.mark.parametrize("radius", [1.0, 1.5, 2.0, 3.7, 5.0, 8.0])
def test_the_small_radius_dilation_and_erosion_equal_the_disk_morphology_of_scipy_on_every_pixel(radius):
    from scipy import ndimage

    from tissuetie.tissue import _disk, dilate, erode

    rng = np.random.default_rng(int(radius * 10))
    for shape, density in (((60, 80), 0.03), ((101, 57), 0.5), ((120, 120), 0.9)):
        m = rng.random(shape) < density
        m[:4] = True
        want_d = ndimage.binary_dilation(m, structure=_disk(radius))
        want_e = ndimage.binary_erosion(m, structure=_disk(radius), border_value=1)
        assert np.array_equal(dilate(m, radius), want_d)
        assert np.array_equal(erode(m, radius), want_e)


def test_filling_the_holes_with_the_component_labels_equals_scipys_fill_on_every_pixel():
    from scipy import ndimage

    from tissuetie.tissue import fill_holes

    rng = np.random.default_rng(4)
    for shape in ((1, 1), (1, 9), (7, 1), (30, 40), (101, 57)):
        for density in (0.0, 0.1, 0.3, 0.5, 0.7, 1.0):
            for grown in (False, True):
                m = rng.random(shape) < density
                if grown:
                    m = ndimage.binary_dilation(m, iterations=2)
                assert np.array_equal(fill_holes(m), ndimage.binary_fill_holes(m))


def _whole_drop_small(m, min_px):
    from tissuetie.tissue import _components

    n, lab, sizes = _components(m)
    if n == 0:
        return m
    keep = sizes >= min_px
    keep[0] = False
    return keep[lab]


def _whole_fill_holes(m, max_px):
    from tissuetie.tissue import _components

    n, lab, sizes = _components(~m)
    if n == 0:
        return m
    border = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    fill = sizes <= max_px
    fill[0] = False
    fill[border] = False
    return m | fill[lab]


def test_dropping_small_parts_and_filling_small_holes_inside_the_bounding_box_equals_doing_it_on_the_whole_array():
    from scipy import ndimage

    from tissuetie.tissue import _drop_small, _fill_holes, fill_holes

    rng = np.random.default_rng(8)
    for shape in ((1, 1), (6, 40), (50, 60), (120, 90)):
        for density in (0.0, 0.05, 0.3, 0.6, 0.95, 1.0):
            for shift in (0, 1):
                m = rng.random(shape) < density
                if shift:
                    pad = np.zeros_like(m)
                    h, w = shape
                    pad[h // 4: h - h // 5, w // 5: w - w // 3] = m[h // 4: h - h // 5, w // 5: w - w // 3]
                    m = pad
                m = ndimage.binary_dilation(m, iterations=shift)
                for limit in (0, 3, 25, 400):
                    assert np.array_equal(_drop_small(m, limit), _whole_drop_small(m, limit))
                    assert np.array_equal(_fill_holes(m, limit), _whole_fill_holes(m, limit))
                assert np.array_equal(fill_holes(m), ndimage.binary_fill_holes(m))


def test_an_overview_larger_than_the_cache_limit_is_read_again_and_a_small_one_is_shared(slide, monkeypatch):
    from tissuetie import pyramid

    pyr = PlainImage(np.full((400, 500, 3), 200, np.uint8), UM)
    first = pyr.at_resolution(4.0)
    assert pyr.at_resolution(4.0) is first
    pyr = PlainImage(np.full((400, 500, 3), 200, np.uint8), UM)
    monkeypatch.setattr(pyramid, "OVERVIEW_CACHE_MB", 0)
    big = pyr.at_resolution(4.0)
    again = pyr.at_resolution(4.0)
    assert again is not big and np.array_equal(again, big)


def _whole_image_tissue(image, um_per_px, settings):
    from scipy import ndimage

    from tissuetie import tissue as t

    px2 = um_per_px ** 2
    valid = t._max3(image) > t.PADDING
    c = t._spread(image)
    thr = float(np.clip(t._otsu(c[valid]) if valid.any() else settings.chroma_floor, settings.chroma_floor, settings.chroma_ceil))
    if settings.median_um > 0:
        k = max(3, int(round(settings.median_um / um_per_px)) | 1)
        image = ndimage.median_filter(image, size=(k, k, 1))
    m = t.stained(image, thr)
    m = t._drop_small(m, settings.min_object_um2 / px2)
    r = settings.close_um / um_per_px
    m = t.erode(t.dilate(m, r), r) & valid
    m = t._fill_holes(m, settings.max_hole_um2 / px2)
    return t._drop_small(m, settings.min_tissue_um2 / px2), thr


@pytest.mark.parametrize("median_um", [0.0, 12.0])
def test_a_tissue_mask_found_in_bands_equals_the_one_found_on_the_whole_image(monkeypatch, median_um):
    from dataclasses import replace

    from scipy import ndimage

    from tissuetie import tissue as t

    rng = np.random.default_rng(12)
    h, w = 300, 410
    blobs = ndimage.gaussian_filter(rng.random((h, w)), 9) > 0.5
    image = np.full((h, w, 3), 235, np.uint8)
    image[blobs] = (150 + rng.integers(0, 25, (blobs.sum(), 1)) * np.array([[1, 0.2, 1.2]])).astype(np.uint8)
    image[:20] = 0
    noise = rng.integers(-6, 7, image.shape)
    image = np.clip(image.astype(int) + noise, 0, 255).astype(np.uint8)
    monkeypatch.setattr(t, "BAND_ROWS", 37)
    for settings in (replace(t.TissueSettings(), median_um=median_um, um_per_px=4.0),
                     replace(t.POROUS, median_um=median_um)):
        want, thr = _whole_image_tissue(image, settings.um_per_px, settings)
        got = t.detect_tissue(image, settings.um_per_px, settings)
        assert want.sum() > 50 and not want.all()
        assert got.chroma_threshold == thr
        assert np.array_equal(got.mask, want)


def _whole_canvas_occupancy(points_img, shape, um_per_px, radius_um, settings):
    from scipy import ndimage

    from tissuetie.tissue import _drop_small, dilate, erode

    m = np.zeros(shape, bool)
    p = np.floor(points_img / um_per_px).astype(int)
    ok = (p[:, 0] >= 0) & (p[:, 0] < shape[1]) & (p[:, 1] >= 0) & (p[:, 1] < shape[0])
    m[p[ok, 1], p[ok, 0]] = True
    r = radius_um / um_per_px
    m = ndimage.binary_fill_holes(erode(dilate(m, r), r))
    if settings is not None:
        m = _drop_small(m, settings.min_tissue_um2 / um_per_px ** 2)
    return m


def test_the_area_a_layer_occupies_found_on_a_window_around_it_equals_the_one_found_on_the_whole_canvas():
    from tissuetie.propose.geometry import occupancy
    from tissuetie.tissue import TissueSettings

    rng = np.random.default_rng(10)
    settings = TissueSettings(min_tissue_um2=200.0)
    shape, um = (260, 340), 4.0
    for radius in (4.0, 12.0, 30.0, 44.0):
        for lo, hi in (((120, 80), (700, 600)), ((0, 0), (1300, 1000)), ((-200, -100), (300, 250)), ((900, 700), (1500, 1100))):
            points = rng.uniform(lo, hi, (400, 2))
            points = np.vstack([points, rng.normal(np.mean([lo, hi], axis=0), 80.0, (300, 2))])
            for use in (None, settings):
                got = occupancy(points, shape, um, radius, use)
                want = _whole_canvas_occupancy(points, shape, um, radius, use)
                assert got.shape == shape and np.array_equal(got, want)
    assert not occupancy(np.array([[-500.0, -500.0]]), shape, um, 8.0).any()


def test_distances_to_a_target_found_on_a_window_equal_those_found_on_the_whole_array():
    from tissuetie import align
    from tissuetie.tissue import _distance

    rng = np.random.default_rng(11)
    for _ in range(12):
        target = np.zeros((300, 400), bool)
        for _ in range(int(rng.integers(1, 6))):
            y, x = rng.integers(0, 300), rng.integers(0, 400)
            target[max(y - 3, 0):y + 4, max(x - 5, 0):x + 6] = True
        iy, ix = rng.integers(100, 160, 60), rng.integers(150, 260, 60)
        want = _distance(~target)[iy, ix]
        assert np.array_equal(align._distance_to(target, iy, ix), want)
        assert np.array_equal(align._distance_to(target, iy, ix, whole_target=True), want)
    assert len(align._distance_to(target, np.zeros(0, int), np.zeros(0, int))) == 0


@pytest.mark.parametrize("radius", [8.5, 12.0, 20.0, 31.4])
def test_a_large_dilation_and_erosion_found_in_bands_equal_the_whole_array_distance_rule(monkeypatch, radius):
    from scipy import ndimage

    from tissuetie import tissue as t

    rng = np.random.default_rng(5)
    monkeypatch.setattr(t, "BAND_ROWS", 23)
    sparse = rng.random((260, 190)) < 0.004
    holes = ~(rng.random((260, 190)) < 0.004)
    holes[:, 90] = True
    blobs = ndimage.gaussian_filter(rng.random((260, 190)), 4) > 0.52
    single = np.zeros((260, 190), bool)
    single[[111, 170, 240], [90, 40, 150]] = True
    for m in (single, sparse, holes, blobs):
        assert 0 < m.sum() < m.size
        assert np.array_equal(t.dilate(m, radius), t._distance(~m) <= radius)
        assert np.array_equal(t.erode(m, radius), t._distance(m) > radius)


def test_finding_the_tissue_in_a_pyramid_gives_the_mask_found_on_its_overview(slide):
    from tissuetie import tissue as t

    pyr = slide["pyr"]
    want = t.detect_tissue(pyr.at_resolution(t.POROUS.um_per_px), t.POROUS.um_per_px, t.POROUS)
    got = t.find_tissue(pyr, t.POROUS)
    assert np.array_equal(got.mask, want.mask) and got.chroma_threshold == want.chroma_threshold
