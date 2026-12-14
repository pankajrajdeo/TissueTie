import numpy as np
import pytest

from tissuetie import align, offsets
from tissuetie.align import measure, search
from tissuetie.propose import run as proposers
from tissuetie.propose.nucleus_density import REPORT, SELECT, WINDOW_UM, _he_nuclei, in_part
from tissuetie.pyramid import PlainImage
from tissuetie.settings import Settings
from tissuetie.tissue import POROUS, TissueMask, TissueSettings, find_tissue
from synthetic_histology import _section_image

UM = 0.5


@pytest.fixture(scope="module")
def slide():
    rng = np.random.default_rng(6)
    img, _, cells = _section_image(rng, 2600, 2400, UM, (2600 * UM * 0.4, 2400 * UM * 0.55, 90.0))
    pyr = PlainImage(img, UM)
    return {"pyr": pyr, "mask": find_tissue(pyr, POROUS), "cells": cells}


def _layer(cells, shift=None, seed=1):
    rng = np.random.default_rng(seed)
    nuclei = cells + rng.normal(0, 0.6, cells.shape)
    if shift is not None:
        nuclei = nuclei + shift
    return nuclei + rng.normal(0, 2.0, nuclei.shape), nuclei


def _measure(slide, xy, nuclei, **kw):
    return measure(slide["pyr"], xy, nuclei, slide["mask"], pairing="same_section", unit="cells", settings=Settings(),
                   settle=True, **kw)


def _displaced_windows(cells, share, mag=33.0, seed=3):
    keys = np.unique(np.floor(cells / WINDOW_UM).astype(int), axis=0)
    off = keys[np.random.default_rng(seed).permutation(len(keys))[:int(round(share * len(keys)))]]
    off = {tuple(k) for k in off}

    def shift(points):
        k = np.floor(points / WINDOW_UM).astype(int)
        inside = np.array([tuple(r) in off for r in k])
        x0 = k[:, 0] * WINDOW_UM
        wrapped = x0 + np.mod(points[:, 0] - x0 + mag, WINDOW_UM)
        return np.where(inside[:, None], np.c_[wrapped - points[:, 0], np.zeros(len(points))], 0.0)

    return shift


def test_all_windows_exact_is_nucleus_verified_with_the_error_and_the_shares_reported(slide):
    xy, nuclei = _layer(slide["cells"])
    r = _measure(slide, xy, nuclei)
    m = r["measurement"]
    assert r["tier"] == "nucleus_verified" and not r["marginal"]
    assert m["covered_share"] >= 0.9 and m["passed_share"]["nucleus_level"] >= 0.9
    assert m["registration_error_um"]["p90"] <= 3.0 and m["registration_error_um"]["p90_interval"][1] <= 3.0
    assert m["scatter"]["p90_um"] is not None and "detector" in m["scatter"]["includes"]
    assert m["comparison"]["n_squares"] >= 1 and m["cross_check"]["agrees"]
    assert r["residual_p90_um"] == m["registration_error_um"]["p90"]
    wm = m["window_map"]
    assert len(wm) == m["n_windows"] and {"x", "y", "size_um", "state", "n_points", "offset_um", "length_um", "report"} <= set(wm[0])
    assert all(w["passed_nucleus_level"] for w in wm if w["state"] == "measured")
    import json
    json.dumps(m)


@pytest.mark.parametrize("share", [0.3, 0.5, 0.7])
def test_a_section_with_part_of_its_windows_far_off_is_neither_nucleus_nor_tissue_verified(slide, share):
    shift = _displaced_windows(slide["cells"], share)
    xy, nuclei = _layer(slide["cells"])
    xy, nuclei = xy + shift(nuclei), nuclei + shift(nuclei)
    r = _measure(slide, xy, nuclei)
    assert r["tier"] == "pending", (share, r["measurement"])
    m = r["measurement"]
    assert m["covered_share"] < Settings().window_covered_share_min or m["passed_share"]["tissue_level"] < 0.9
    assert "needs" in m["reason"] and ("covered share" in m["reason"] or "passed share" in m["reason"])


def test_windows_that_find_no_agreement_lower_the_coverage_and_never_show_as_an_error(slide):
    shift = _displaced_windows(slide["cells"], 0.7, mag=97.0)
    xy, nuclei = _layer(slide["cells"])
    xy, nuclei = xy + shift(nuclei), nuclei + shift(nuclei)
    r = _measure(slide, xy, nuclei)
    b = r["nucleus"]
    assert r["tier"] == "pending" and b["inconclusive_share"] >= 0.3 and b["covered_share"] < Settings().window_covered_share_min
    assert "n_failed" not in r["measurement"] and r["residual_p90_um"] != align.SEARCH_UM


def _decoy_layer(cells, share, mag, seed=4):
    keys, counts = np.unique(np.floor(cells / WINDOW_UM).astype(int), axis=0, return_counts=True)
    eligible = keys[counts >= 60]
    n = int(round(share * len(keys)))
    chosen = {tuple(k) for k in eligible[np.random.default_rng(seed).permutation(len(eligible))[:n]]}
    xy, nuclei = _layer(cells)

    def add(points):
        k = np.array([tuple(r) in chosen for r in np.floor(points / WINDOW_UM).astype(int)])
        return np.vstack([points, points[k] + [mag, 0.0], points[k] + [mag + 0.8, 0.0]])

    return add(xy), add(nuclei)


def test_windows_whose_peak_is_spurious_are_resolved_at_their_neighbours_offset(slide):
    xy, nuclei = _decoy_layer(slide["cells"], 0.12, 35.0)
    r = _measure(slide, xy, nuclei, part=None)
    m = r["measurement"]
    assert r["tier"] == "nucleus_verified", m
    assert m["n_resolved_by_neighbours"] >= 3 and m["neighbour_test"]["suspect"] >= 3
    assert m["covered_share"] >= Settings().window_covered_share_min
    resolved = [w for w in m["window_map"] if w["resolved_by_neighbours"]]
    assert resolved and all(w["state"] == "measured" and w["length_um"] < 3.0 for w in resolved)


def test_without_the_neighbour_test_the_same_windows_pull_the_section_down(slide):
    xy, nuclei = _decoy_layer(slide["cells"], 0.12, 35.0)
    recs = align.window_records(slide["pyr"], nuclei, align.tissue_windows(slide["mask"]), neighbours=False)
    ok = recs["state"] == offsets.MEASURED
    assert (recs["err"][ok] > 28.0).mean() > 0.05


def test_a_block_that_moved_together_stays_measured_and_over_the_limit(slide):
    xy, nuclei = _layer(slide["cells"])
    inside = nuclei[:, 0] < np.quantile(nuclei[:, 0], 0.5)
    sh = np.where(inside[:, None], [9.0, 0.0], [0.0, 0.0])
    r = _measure(slide, xy + sh, nuclei + sh, part=None)
    m = r["measurement"]
    cx = np.quantile(nuclei[:, 0], 0.25)
    block = [w for w in m["window_map"] if (w["x"] + 0.5) * WINDOW_UM < cx + 80 and w["state"] == "measured"]
    assert len(block) >= 3 and abs(np.median([w["length_um"] for w in block]) - 9.0) < 1.5
    assert m["passed_share"]["nucleus_level"] < 0.9 and r["tier"] != "nucleus_verified"
    assert not any(w["resolved_by_neighbours"] for w in block if w["length_um"] > 6.0)


def test_a_block_displaced_beyond_the_search_range_is_refused_for_coverage(slide):
    xy, nuclei = _layer(slide["cells"])
    inside = nuclei[:, 0] < np.quantile(nuclei[:, 0], 0.25)
    sh = np.where(inside[:, None], [97.0, 0.0], [0.0, 0.0])
    r = _measure(slide, xy + sh, nuclei + sh, part=None)
    m = r["measurement"]
    assert r["tier"] == "pending" and m["largest_unread_share"] > Settings().unread_share_max, m
    assert m["inconclusive_share"] > 0.1


@pytest.mark.parametrize("planted,tier", [(0.0, "nucleus_verified"), (5.0, "tissue_verified"), (25.0, "tissue_verified")])
def test_a_planted_global_shift_moves_the_median_offset_by_the_planted_amount(slide, planted, tier):
    xy, nuclei = _layer(slide["cells"])
    r = _measure(slide, xy + [planted, 0.0], nuclei + [planted, 0.0], part=None)
    off = np.array([w["offset_um"] for w in r["measurement"]["window_map"] if w["state"] == "measured"])
    assert abs(np.median(off[:, 0]) + planted) < 0.5 and abs(np.median(off[:, 1])) < 0.5
    assert r["tier"] == tier


def test_the_normalised_median_test_flags_an_isolated_offset_and_not_a_coherent_one():
    xy = np.array([[x * 320.0, y * 320.0] for x in range(5) for y in range(5)])
    off = np.tile([1.0, 0.0], (25, 1)) + np.random.default_rng(0).normal(0, 0.3, (25, 2))
    off[12] = [30.0, 5.0]
    ref = offsets.neighbour_reference(xy, off, np.ones(25, bool))
    assert ref["residual"][12] > offsets.NEIGHBOUR_THRESHOLD and (np.delete(ref["residual"], 12) < 12).all()
    assert np.allclose(ref["median"][12], [1.0, 0.0], atol=0.5)
    off[:] = [15.0, 0.0] + np.random.default_rng(1).normal(0, 0.3, (25, 2))
    ref = offsets.neighbour_reference(xy, off, np.ones(25, bool))
    assert np.nanmax(ref["residual"]) < 4.0
    few = offsets.neighbour_reference(xy[:3], off[:3], np.ones(3, bool))
    assert np.isnan(few["residual"]).all()


def _lattice_slide(spacing=8.0, size_um=700.0):
    rng = np.random.default_rng(2)
    n = int(size_um / UM)
    img = np.empty((n, n, 3), np.float32)
    img[:] = (228, 140, 185)
    img += rng.normal(0, 1.5, img.shape)
    g = np.arange(spacing, size_um - spacing, spacing)
    gx, gy = np.meshgrid(g, g)
    truth = np.c_[gx.ravel(), gy.ravel()] + rng.normal(0, 0.5, (gx.size, 2))
    r = int(np.ceil(3.0 / UM))
    off = (np.arange(-r, r + 1) + 0.5)
    for x, y in truth:
        i, j = int(y / UM), int(x / UM)
        yy, xx = np.meshgrid(i + off - 0.5, j + off - 0.5, indexing="ij")
        patch = ((xx + 0.5) * UM - x) ** 2 + ((yy + 0.5) * UM - y) ** 2 <= 2.5 ** 2
        sl = (slice(i - r, i + r + 1), slice(j - r, j + r + 1))
        img[sl][patch] = (95, 55, 140)
    pyr = PlainImage(np.clip(img, 0, 255).astype(np.uint8), UM)
    return pyr, find_tissue(pyr, POROUS), truth


def test_a_lattice_shifted_by_one_period_is_not_nucleus_verified():
    pyr, mask, truth = _lattice_slide()
    rng = np.random.default_rng(3)
    layer = truth + [8.0, 0.0] + rng.normal(0, 0.3, truth.shape)
    r = measure(pyr, layer, layer, mask, pairing="same_section", unit="cells", settings=Settings(), settle=True)
    assert r["tier"] != "nucleus_verified"
    assert r["nucleus"]["n_ambiguous"] > 0


def test_a_window_reports_how_close_its_second_peak_is():
    rng = np.random.default_rng(4)
    nuc = rng.uniform(-40, 200, (rng.poisson(2e-3 * 240 ** 2), 2))
    pts = nuc[(nuc >= 0).all(axis=1) & (nuc < 160).all(axis=1)]
    res = offsets.window_offset([(nuc, pts + [3.0, -2.0], 0.0, 0.0)])
    assert res["state"] == offsets.MEASURED and res["peak_ratio"] < offsets.PEAK_RATIO_MAX
    assert np.allclose(res["offset"], [-3.0, 2.0], atol=0.3)


def test_nucleus_centroids_are_in_pixel_edge_coordinates():
    img = np.full((600, 600, 3), 235, np.uint8)
    yy, xx = np.mgrid[0:600, 0:600]
    img[(xx - 120) ** 2 + (yy - 100) ** 2 <= 36] = (90, 50, 140)
    got = _he_nuclei(PlainImage(img, 0.5), 0.0, 0.0, 0.0)
    assert len(got) == 1
    assert np.allclose(got[0], [(120 + 0.5) * 0.5, (100 + 0.5) * 0.5], atol=0.05)


def test_window_shifts_are_sub_micrometre():
    from tissuetie.propose.nucleus_density import _density, _shift

    rng = np.random.default_rng(1)
    a = rng.uniform(10, 230, (400, 2))
    da = _density(a, 240, 2.0)
    for true in ([0.4, 0.0], [-1.3, 2.7], [3.5, -0.6]):
        dx, dy, _ = _shift(da, _density(a - true, 240, 2.0), 40)
        assert np.hypot(dx - true[0], dy - true[1]) < 0.2


def test_tied_orientations_are_all_kept_for_a_near_symmetric_footprint():
    from tissuetie.align import COARSE_KEEP, coarse_keep
    from tissuetie.propose.footprint import coarse_candidates

    um = 8.0
    Y, X = np.mgrid[0:400, 0:400]
    mask = ((X - 200) / 150) ** 2 + ((Y - 200) / 150) ** 2 <= 1
    mask |= (X > 290) & (X < 300) & (Y > 190) & (Y < 215)
    tissue = TissueMask(mask, um, 20.0, TissueSettings(um_per_px=um, porous=True, close_um=40.0))
    rng = np.random.default_rng(0)
    cloud = rng.uniform(-1, 1, (6000, 2)) * 1200
    cloud = cloud[np.hypot(*cloud.T) <= 1200]
    cloud = np.vstack([cloud, np.c_[rng.uniform(1170, 1250, 60), rng.uniform(-60, 60, 60)]])
    layer = cloud @ np.array([[0, -1], [1, 0]]).T + 5000.0
    cands = coarse_candidates(layer, tissue, {"matrix": np.eye(3).tolist()})
    top = cands[0]["coarse_iou"]
    tied = [c for c in cands if top - c["coarse_iou"] < 0.002]
    kept, info = coarse_keep(cands)
    assert COARSE_KEEP >= len(tied) and len(kept) >= len(tied)
    assert info["tied"] >= len(tied) and info["ratio_second_to_best"] > 0.99


class _Spy:
    def __init__(self, monkeypatch):
        self.parts = []
        real = proposers.measure

        def spy(*a, **kw):
            self.parts.append(kw.get("part"))
            return real(*a, **kw)

        monkeypatch.setattr(proposers, "measure", spy)


def _task(slide, start, nuclei, xy, source, **kw):
    return proposers.Task(slide["pyr"], slide["mask"], xy, nuclei, start, source, "same_section", "cells", Settings(), **kw)


def test_a_stored_fit_that_is_run_again_is_measured_on_report_windows_only(slide, monkeypatch):
    xy, nuclei = _layer(slide["cells"])
    spy = _Spy(monkeypatch)
    out = proposers.run(_task(slide, {"matrix": np.eye(3).tolist()}, nuclei, xy, "fit"))
    assert spy.parts == [SELECT, REPORT] and out["result"]["measurement"]["windows"] == "report"
    assert all(p in (REPORT, SELECT) for p in spy.parts)


def test_a_supplied_frame_that_is_never_fitted_is_measured_on_every_window(slide, monkeypatch):
    xy, nuclei = _layer(slide["cells"])
    spy = _Spy(monkeypatch)
    out = proposers.run(_task(slide, {"matrix": np.eye(3).tolist()}, nuclei, xy, "supplied", search=False))
    assert spy.parts == [None] and out["result"]["measurement"]["windows"] == "all"


def test_a_supplied_start_stays_when_no_candidate_reaches_a_tier(slide):
    rng = np.random.default_rng(9)
    xy = rng.uniform([0, 0], [500, 450], (len(slide["cells"]), 2))
    start = {"matrix": np.eye(3).tolist()}
    out = proposers.run(_task(slide, start, xy + rng.normal(0, 2.0, xy.shape), xy, "supplied"))
    assert out["first"]["tier"] == "pending"
    assert not out["kept"] and not out.get("proposed_unverified") and out["transform"] == start
    assert out["source"] == "supplied" and "proposed_unverified" not in out["needs_review"]


def test_a_start_that_is_not_supplied_also_stays_when_no_candidate_reaches_a_tier_and_none_is_measurably_better(slide):
    rng = np.random.default_rng(9)
    xy = rng.uniform([0, 0], [500, 450], (len(slide["cells"]), 2))
    start = {"matrix": np.eye(3).tolist()}
    out = proposers.run(_task(slide, start, xy + rng.normal(0, 2.0, xy.shape), xy, "fit"))
    assert out["first"]["tier"] == "pending"
    assert not out["kept"] and not out.get("proposed_unverified") and out["transform"] == start
    assert "proposed_unverified" not in out["needs_review"]


def test_a_refinement_that_lowers_the_error_within_one_tier_is_kept(slide):
    xy, nuclei = _layer(slide["cells"], shift=[7.0, 0.0])
    strict = Settings(nucleus_residual_um=0.05)
    found = search(slide["pyr"], slide["mask"], xy, nuclei, np.eye(3), "tissue_verified", settings=strict)
    assert found["start_select"]["tier"] == "tissue_verified" and found["select"]["tier"] == "tissue_verified"
    assert found["kept"] and found["improvement"]["lower_um"] > 0
    assert found["result"]["residual_p90_um"] < 1.0 and found["result"]["measurement"]["windows"] == "report"


def test_a_start_displaced_by_25_um_is_recovered_by_the_detector_free_profile_candidate(slide):
    xy, nuclei = _layer(slide["cells"], shift=[25.0, -10.0])
    found = search(slide["pyr"], slide["mask"], xy, nuclei, np.eye(3), "pending", settings=Settings(nucleus_residual_um=0.05))
    names = [c["candidate"] for c in found["candidates"]]
    prof = [c for c in found["candidates"] if c["candidate"] == "start+profile_translation"]
    assert prof, names
    t = np.asarray(prof[0]["transform"]["matrix"])[:2, 2]
    assert np.hypot(*(t - [-25.0, 10.0])) < 1.0
    assert found["kept"] and found["result"]["residual_p90_um"] < 3.0


def test_a_refinement_that_lowers_the_passed_share_is_not_kept(slide, monkeypatch):
    xy, nuclei = _layer(slide["cells"], shift=[7.0, 0.0])
    real = align.keep_decision

    def lowered(start, cand, seed, rivals=1):
        cand["nucleus"] = {**cand["nucleus"], "passed_share_tissue_level": 0.0}
        cand["tier"] = start["tier"]
        return real(start, cand, seed, rivals)

    monkeypatch.setattr(align, "keep_decision", lowered)
    found = search(slide["pyr"], slide["mask"], xy, nuclei, np.eye(3), "pending", settings=Settings())
    assert not found["kept"] and "passed share" in found["why_not"]


def _patched_field(monkeypatch, density, noise=0.7, miss=0.2, seed=0, shift=(0.0, 0.0), side=1920.0):
    rng = np.random.default_rng(seed)
    truth = rng.uniform(0, side, (rng.poisson(density * side * side), 2))
    he = truth[rng.random(len(truth)) >= miss]
    he = he + rng.normal(0, noise, he.shape)
    ly = truth[rng.random(len(truth)) >= miss]
    ly = ly + rng.normal(0, noise, ly.shape) + shift

    def nuclei(pyr, x0, y0, margin):
        k = (he[:, 0] >= x0 - margin) & (he[:, 0] < x0 + WINDOW_UM + margin) & (he[:, 1] >= y0 - margin) & \
            (he[:, 1] < y0 + WINDOW_UM + margin)
        return he[k]

    monkeypatch.setattr(align, "_he_nuclei", nuclei)
    cells = np.arange(1, int(side // WINDOW_UM) - 1)
    wins = [(cx * WINDOW_UM, cy * WINDOW_UM) for cx in cells for cy in cells if in_part(cx, cy, REPORT)]
    return ly, wins


@pytest.mark.parametrize("density", [4e-4, 3e-4])
def test_sparse_tissue_is_measured_by_pooling_windows_of_the_same_set_only(monkeypatch, density):
    ly, wins = _patched_field(monkeypatch, density)
    recs = align.window_records(None, ly, wins)
    pooled = [u for u in recs["units"] if len(u["windows"]) > 1]
    assert pooled and all(w in wins for u in recs["units"] for w in u["windows"])
    assert all(max(np.ptp(np.array(u["windows"]), axis=0)) <= (offsets.GROW_SIDES - 1) * WINDOW_UM for u in pooled)
    assert (recs["state"] != offsets.NOT_MEASURABLE).mean() > 0.6
    done = recs["state"] == offsets.MEASURED
    assert done.any() and np.median(recs["err"][done]) < 1.5


def test_a_section_too_sparse_to_measure_is_pending_and_says_how_much_was_covered(monkeypatch):
    ly, wins = _patched_field(monkeypatch, 3e-5)
    blk = align.nucleus_residual(None, ly, None, nuclei=True, windows=wins, settings=Settings())
    assert not blk["measured"] and blk["covered_share"] < 0.5 and "covered share is 0.00" in blk["reason"]
    assert align.tier("same_section", "cells", blk, None, Settings()) == "pending"


def test_a_pending_reason_names_each_failed_condition_with_its_value_and_need_binding_one_first():
    m = {"n_measurable": 20, "n_measured": 16, "covered_share": 0.7, "passed_share_tissue_level": 0.7,
         "passed_share_nucleus_level": 0.2}
    said = align.pending_reason(m, Settings())
    assert said == ("The passed share is 0.70 and the tissue level needs 0.90; "
                    "the covered share is 0.70 and the tier needs 0.75.")
    assert align.pending_reason({**m, "covered_share": 0.95, "passed_share_tissue_level": 0.95}, Settings()) is None
    assert "below" not in said and "No candidate" not in said
    from tissuetie import project
    assert project._reason_text("pending", {"measurement": {"reason": said}}) == said
    assert project._reason_text("pending", {}) == project.REASON_TEXT["pending"]


def _capture_slide():
    rng = np.random.default_rng(6)
    img, _, cells = _section_image(rng, 3200, 3000, UM, (3200 * UM * 0.4, 3000 * UM * 0.55, 90.0))
    pyr = PlainImage(img, UM)
    return pyr, find_tissue(pyr, POROUS), cells


def test_a_capture_area_smaller_than_the_section_does_not_fail_a_correct_placement():
    pyr, mask, cells = _capture_slide()
    mid = np.median(cells[:, 0])
    left = cells[cells[:, 0] < mid]
    full = align.tissue_residual(cells, mask)
    half = align.tissue_residual(left, mask)
    assert full["measured"] and full["residual_p90_um"] < 28.0
    assert half["measured"] and half["residual_p90_um"] < 28.0, half
    assert 0.1 <= half["outline_used_share"] < full["outline_used_share"] + 1e-9
    moved = align.tissue_residual(left + [150.0, 0.0], mask)
    assert not moved["measured"] or moved["residual_p90_um"] > 28.0


def test_too_little_usable_outline_is_inconclusive_not_failed():
    pyr, mask, cells = _capture_slide()
    c = cells[np.hypot(*(cells - cells.mean(axis=0)).T) < 220.0]
    r = align.tissue_residual(c, mask)
    assert not r["measured"] and r["inconclusive"] and r["residual_p90_um"] is None
    assert r["outline_used_share"] < r["outline_used_min"] and r["share_on_tissue"] > 0.9
    on = align.layer_on_tissue(r, Settings(), mask)
    assert on["measured"] and on["ok"]


def test_the_same_section_at_0_2_and_0_5_um_per_pixel_gives_the_same_states_and_offsets():
    from PIL import Image

    rng = np.random.default_rng(6)
    w, h = 3200, 3000
    img, _, cells = _section_image(rng, w, h, 0.2, (w * 0.2 * 0.4, h * 0.2 * 0.55, 60.0))
    img = np.clip(img, 0, 255).astype(np.uint8)
    coarse = np.asarray(Image.fromarray(img).resize((int(w * 0.4), int(h * 0.4)), Image.Resampling.BOX))
    _, nuclei = _layer(cells)
    got = {}
    for um, arr in ((0.2, img), (0.5, coarse)):
        pyr = PlainImage(arr, um)
        recs = align.window_records(pyr, nuclei, align.tissue_windows(find_tissue(pyr, POROUS)))
        ok = recs["state"] == offsets.MEASURED
        got[um] = (recs["state"], np.median(recs["offset"][ok], axis=0))
    assert (got[0.2][0] == got[0.5][0]).all() and (got[0.2][0] == offsets.MEASURED).all()
    assert np.hypot(*(got[0.2][1] - got[0.5][1])) < 0.5


def test_the_largest_connected_group_of_unread_windows_is_measured_over_every_pool():
    from tissuetie.offsets import INCONCLUSIVE, MEASURED, NOT_MEASURABLE

    w = 160.0
    cells = {(0, 0): INCONCLUSIVE, (1, 1): INCONCLUSIVE, (2, 1): INCONCLUSIVE, (5, 5): INCONCLUSIVE, (3, 3): MEASURED,
             (4, 4): MEASURED, (7, 7): NOT_MEASURABLE, (8, 8): MEASURED}
    keys = list(cells)
    pools = [{"x": np.array([k[0] * w for k in keys[:4]]), "y": np.array([k[1] * w for k in keys[:4]]),
              "state": np.array([cells[k] for k in keys[:4]])},
             {"x": np.array([k[0] * w for k in keys[4:]]), "y": np.array([k[1] * w for k in keys[4:]]),
              "state": np.array([cells[k] for k in keys[4:]])}]
    got = align.largest_unread(pools)
    assert got["windows"] == 3 and got["n_windows"] == 7 and abs(got["share"] - 3 / 7) < 1e-3
    assert align.largest_unread([{"x": np.zeros(0), "y": np.zeros(0), "state": np.zeros(0, int)}])["share"] == 0.0


def test_the_window_map_lists_every_in_tissue_window_with_its_set_and_the_report_numbers_are_unchanged(slide):
    from tissuetie.propose.nucleus_density import FIT

    xy, nuclei = _layer(slide["cells"])
    r = measure(slide["pyr"], xy, nuclei, slide["mask"], pairing="same_section", unit="cells", settings=Settings(), settle=True,
                part=REPORT, windows="all")
    m = r["measurement"]
    wm = m["window_map"]
    sets = {w["set"] for w in wm}
    assert sets == {"fit", "select", "report"}
    assert all(w["report"] == (w["set"] == "report") for w in wm)
    assert all(bool(in_part(w["x"], w["y"], FIT)) == (w["set"] == "fit") for w in wm)
    assert sum(w["report"] for w in wm) == m["n_windows"]
    assert len({(w["x"], w["y"]) for w in wm}) == len(wm)
    assert len(wm) > m["n_windows"]


def test_a_pending_reason_names_why_the_windows_were_unread_and_the_untested_ones():
    m = {"n_windows": 40, "n_measurable": 38, "n_measured": 20, "n_inconclusive": 18, "n_ambiguous": 6, "covered_share": 0.55,
         "passed_share_tissue_level": 1.0, "neighbour_test": {"untested": 4}}
    said = align.pending_reason(m, Settings())
    assert "18 of 40 windows could not be read" in said and "6 of them had two offsets" in said
    assert "4 suspect or unread windows were left untested" in said


def test_a_measure_reads_the_cell_layer_only_when_asked_or_when_the_nucleus_layer_is_not_measured_and_changes_nothing_else(slide, monkeypatch):
    xy, nuclei = _layer(slide["cells"])
    calls = []
    real = align.nucleus_residual

    def spy(*a, **kw):
        calls.append(bool(kw.get("nuclei")))
        return real(*a, **kw)

    monkeypatch.setattr(align, "nucleus_residual", spy)
    both = align.measure(slide["pyr"], xy, nuclei, slide["mask"], pairing="same_section", unit="cells", settings=Settings(),
                         part=SELECT, outline=False, cell_layer=True)
    only = align.measure(slide["pyr"], xy, nuclei, slide["mask"], pairing="same_section", unit="cells", settings=Settings(),
                         part=SELECT, outline=False)
    assert calls == [True, False, True]
    assert only["cells"] is None and both["cells"] is not None
    assert only["tier"] == both["tier"] and only["residual_p90_um"] == both["residual_p90_um"]


def _reference_detect(img, um, s=None):
    from scipy import ndimage

    from tissuetie.propose.nucleus_density import PADDING
    from tissuetie.stain import FeatureSettings

    s = s or FeatureSettings()
    od = -np.log10(np.maximum(img.astype(np.float32), 1.0) / 255.0)
    h = od[..., 0] - s.green_weight * od[..., 1]
    pad = img.max(axis=-1) <= PADDING
    h[pad] = 0
    dog = ndimage.gaussian_filter(h, s.blob_um / um) - ndimage.gaussian_filter(h, s.background_um / um)
    noise = 1.4826 * np.median(np.abs(dog - np.median(dog)))
    size = 2 * int(round(s.separation_um / um)) + 1
    glass = ndimage.binary_dilation(img.min(axis=-1) > s.glass_level, iterations=max(1, int(round(s.glass_margin_um / um))))
    peak = (dog == ndimage.maximum_filter(dog, size=size)) & (dog > s.contrast_z * noise) & ~glass & ~pad
    y, x = np.nonzero(peak)
    return np.c_[x + 0.5, y + 0.5]


def test_the_opencv_detector_returns_the_peaks_of_the_scipy_reference_within_rounding_ties(slide):
    from tissuetie.propose.nucleus_density import NUCLEUS_UM_PER_PX, detect_nuclei

    um, differing, total = NUCLEUS_UM_PER_PX, 0, 0
    for k in range(20):
        x0, y0 = 30.0 + 37.0 * k, 25.0 + 29.0 * k
        img = slide["pyr"].read_um(x0, y0, 320.0, 320.0, int(320 / um), int(320 / um))
        a, b = detect_nuclei(img, um), _reference_detect(img, um)
        sa, sb = {tuple(p) for p in a.tolist()}, {tuple(p) for p in b.tolist()}
        differing += len(sa ^ sb)
        total += len(sb)
    assert total > 500
    assert differing <= 0.002 * total, (differing, total)


def _blob_image(centres_um, sigma_um, amplitude, size_px=320, seed=0):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size_px, 0:size_px]
    dark = np.zeros((size_px, size_px), np.float32)
    for (cx, cy), a in zip(centres_um, amplitude):
        dark += a * np.exp(-(((xx + 0.5) * UM - cx) ** 2 + ((yy + 0.5) * UM - cy) ** 2) / (2 * sigma_um ** 2))
    img = np.empty((size_px, size_px, 3), np.float32)
    img[..., 0] = 225 - dark + rng.normal(0, 0.3, dark.shape)
    img[..., 1] = 190 - 0.2 * dark + rng.normal(0, 0.3, dark.shape)
    img[..., 2] = 215 - 0.5 * dark + rng.normal(0, 0.3, dark.shape)
    return np.clip(img, 16, 255).astype(np.uint8)


def _lattice(n, jitter, seed):
    rng = np.random.default_rng(seed)
    g = np.arange(n) * (160 / n) + 160 / n / 2
    xs, ys = np.meshgrid(g, g)
    return np.c_[xs.ravel(), ys.ravel()] + rng.uniform(-jitter, jitter, (n * n, 2))


def _recall(found_px, truth_um, tol=1.5):
    from scipy import spatial

    return 0.0 if len(found_px) == 0 else float((spatial.cKDTree(found_px * UM).query(truth_um)[0] <= tol).mean())


def test_a_window_full_of_nuclei_is_read_against_the_sections_quiet_level_not_its_own_raised_one():
    from tissuetie.propose.nucleus_density import detect_nuclei, detect_nuclei_multiscale, scale_responses
    from tissuetie.propose import nucleus_density as nd

    rng = np.random.default_rng(3)
    dense = _lattice(20, 1.5, 1)
    img = _blob_image(dense, 2.0, rng.uniform(40, 110, len(dense)))
    quiet = _blob_image(_lattice(4, 5, 2), 2.0, rng.uniform(40, 110, 16))
    floors = tuple(nd._mad(r) for r in scale_responses(quiet, UM)[0])
    single = _recall(detect_nuclei(img, UM), dense)
    alone = _recall(detect_nuclei_multiscale(img, UM), dense)
    floored = _recall(detect_nuclei_multiscale(img, UM, floors=floors), dense)
    assert floored >= 0.95 and floored - alone >= 0.15 and floored - single >= 0.4, (single, alone, floored)


def test_a_nucleus_of_any_size_is_found_once_by_the_scale_space_maxima():
    from scipy import spatial

    from tissuetie.propose.nucleus_density import detect_nuclei_multiscale

    centres = np.array([[30.0 + 30 * i, 30.0 + 30 * j] for i in range(4) for j in range(4)])
    for sigma in (1.5, 2.5, 3.5):
        found = detect_nuclei_multiscale(_blob_image(centres, sigma, np.full(16, 50.0), seed=1), UM) * UM
        tree = spatial.cKDTree(found)
        counts = [len(tree.query_ball_point(c, 3.0)) for c in centres]
        assert counts == [1] * 16, (sigma, counts)
        assert float(np.max(tree.query(centres)[0])) < 1.0


def test_the_section_noise_floor_is_the_first_quartile_of_the_tissue_windows_noise_per_scale(slide):
    from tissuetie.propose.nucleus_density import scale_responses, section_noise_floors
    from tissuetie.pyramid import PlainImage

    floors = section_noise_floors(slide["pyr"])
    assert floors is not None and len(floors) == 3 and all(f > 0 for f in floors)
    assert section_noise_floors(slide["pyr"]) is floors
    window = slide["pyr"].read_um(400.0, 300.0, 160.0, 160.0, 320, 320)
    from tissuetie.propose.nucleus_density import _mad

    assert all(f <= _mad(r) * 1.5 for f, r in zip(floors, scale_responses(window, UM)[0]))
    glass = PlainImage(np.full((1200, 1200, 3), 245, np.uint8), UM)
    assert section_noise_floors(glass) is None


def _dense_window(seed, keep=0.3, jitter=0.7, shift=(2.0, -1.5), unrelated=False):
    from scipy.spatial import cKDTree

    rng = np.random.default_rng(seed)
    pts = []
    for _ in range(200000):
        if len(pts) >= 450:
            break
        p = rng.uniform(0, 160, 2)
        if not pts or cKDTree(np.array(pts)).query(p)[0] >= 5.0:
            pts.append(p)
    pts = np.array(pts) + 40.0
    chosen = rng.random(len(pts)) < keep
    nuclei = pts[chosen] + shift + rng.normal(0, jitter, (int(chosen.sum()), 2))
    nuclei = np.vstack([nuclei, rng.uniform(40, 200, (int(chosen.sum() * 0.3), 2))])
    if unrelated:
        nuclei = rng.uniform(40, 200, (len(nuclei), 2))
    return [(nuclei, pts, 40.0, 40.0)]


def test_the_match_gates_follow_the_landmark_spacing_and_stay_where_nuclei_are_far_apart():
    assert offsets.gates_for(20.0) == offsets.GATES_UM and offsets.gates_for(13.34) == offsets.GATES_UM
    assert offsets.gates_for(0.0) == offsets.GATES_UM
    assert offsets.gates_for(5.0) == pytest.approx((1.5, 3.0, 4.5))
    assert offsets.gates_for(1.0) == pytest.approx((1.0, 2.0, 3.0))
    assert 5.3 < offsets.layer_spacing(_dense_window(0)) < 6.2


def test_a_dense_window_that_the_fixed_gates_cannot_read_is_read_by_the_gates_that_follow_the_spacing():
    tiles = _dense_window(0)
    fixed = offsets.window_offset(tiles)
    spaced = offsets.window_offset(tiles, gates=offsets.gates_for(offsets.layer_spacing(tiles)))
    assert fixed["state"] == offsets.INCONCLUSIVE and spaced["state"] == offsets.MEASURED
    assert np.hypot(spaced["offset"][0] - 2.0, spaced["offset"][1] + 1.5) < 0.5 and spaced["gate_um"] < 2.0


def test_the_spacing_gates_do_not_read_a_dense_window_whose_nuclei_are_unrelated_to_the_landmarks():
    read = 0
    for seed in range(12):
        tiles = _dense_window(seed, unrelated=True)
        read += offsets.window_offset(tiles, gates=offsets.gates_for(offsets.layer_spacing(tiles)))["state"] == offsets.MEASURED
    assert read == 0


def _records(units):
    n = len(units)
    recs = {"x": np.zeros(n), "y": np.zeros(n), "state": np.array([u["state"] for u in units]), "err": np.full(n, np.nan),
            "offset": np.full((n, 2), np.nan), "unit_of": np.arange(n), "reason": [u.get("reason", "") for u in units],
            "resolved": np.zeros(n, bool), "method": [align.FIRST_READ] * n, "n_points": np.zeros(n, int),
            "block": np.zeros(n, int), "units": [{**u, "windows": [(40.0, 40.0)]} for u in units]}
    for i, u in enumerate(units):
        if u["state"] == offsets.MEASURED:
            recs["offset"][i], recs["err"][i] = u["offset"], u["err"]
    return recs


def test_a_pool_the_first_read_left_without_agreement_is_read_again_rung_by_rung_and_a_measured_one_is_not(monkeypatch):
    from scipy.spatial import cKDTree

    dense = _dense_window(0)
    rng = np.random.default_rng(4)
    sparse_pts = []
    for _ in range(100000):
        p = rng.uniform(0, 160, 2)
        if not sparse_pts or cKDTree(np.array(sparse_pts)).query(p)[0] >= 14.0:
            sparse_pts.append(p)
    sparse_pts = np.array(sparse_pts) + 40.0
    truth = sparse_pts + [1.0, 2.0] + rng.normal(0, 0.5, sparse_pts.shape)
    blind = [(rng.uniform(40, 200, (len(truth), 2)), sparse_pts, 40.0, 40.0)]
    assert offsets.gates_for(offsets.layer_spacing(blind)) == offsets.GATES_UM
    lost = {"state": offsets.INCONCLUSIVE, "reason": "No clear agreement with the nuclei beyond the displaced copies."}
    measured = {"state": offsets.MEASURED, "offset": (0.5, 0.5), "err": 0.7, "reason": ""}
    ambiguous = {"state": offsets.INCONCLUSIVE, "reason": "Ambiguous: a second separated peak is nearly as high."}
    recs = _records([lost, measured, lost, ambiguous])
    tile_sets = [dense, dense, blind, dense]
    scope = [(40.0, 40.0, t[0][0], t[0][1]) for t in tile_sets]
    asked = []

    def multiscale(pyr, x0, y0, margin):
        asked.append(1)
        return truth

    monkeypatch.setattr(align, "_he_nuclei_multiscale", multiscale)
    by = align.retest(None, recs, [[0], [1], [2], [3]], tile_sets, scope)
    assert recs["method"][0] == align.GATE_LADDER and recs["state"][0] == offsets.MEASURED
    assert recs["method"][1] == align.FIRST_READ and recs["offset"][1].tolist() == [0.5, 0.5]
    assert recs["method"][2] == align.MULTI_SCALE and recs["state"][2] == offsets.MEASURED
    assert np.hypot(recs["offset"][2][0] - 1.0, recs["offset"][2][1] - 2.0) < 0.5
    assert recs["state"][3] == offsets.INCONCLUSIVE and recs["method"][3] == align.FIRST_READ
    assert by == {align.GATE_LADDER: 1, align.MULTI_SCALE: 1} and len(asked) == 1


def _grid_result(err, read, seed=0):
    g = np.arange(12) * offsets.WINDOW_UM
    x, y = np.meshgrid(g, g)
    n = x.size
    noise = np.random.default_rng(seed).normal(0, 0.3, n)
    values = np.where(read.ravel(), err.ravel() + noise, np.nan)
    state = np.where(read.ravel(), offsets.MEASURED, offsets.INCONCLUSIVE)
    return {"tier": "pending", "records": {"nucleus": {"x": x.ravel(), "y": y.ravel(), "state": state, "err": values}}}


def _halves():
    col = np.tile(np.arange(12), (12, 1))
    return col < 6, col >= 6


def test_a_candidate_right_everywhere_beats_a_start_right_in_half_the_section_and_unread_in_the_rest():
    left, right = _halves()
    start = _grid_result(np.full((12, 12), 1.0), left, seed=1)
    cand = _grid_result(np.full((12, 12), 1.0), np.ones((12, 12), bool), seed=2)
    won, gain = align.union_decision(start, cand, 0)
    assert won and gain["lower_um"] > 0 and gain["n_only_candidate"] == int(right.sum()) and gain["n_both"] == int(left.sum())


def test_a_candidate_right_everywhere_beats_a_start_that_reads_the_other_half_about_15_um_off():
    left, right = _halves()
    start = _grid_result(np.where(left, 1.0, 15.0), np.ones((12, 12), bool), seed=1)
    cand = _grid_result(np.full((12, 12), 1.0), np.ones((12, 12), bool), seed=2)
    won, gain = align.union_decision(start, cand, 0)
    assert won and gain["mean_um"] > 5.0


def test_a_candidate_that_reads_the_same_share_of_other_windows_with_the_same_errors_does_not_beat_the_start():
    left, right = _halves()
    start = _grid_result(np.full((12, 12), 1.0), left, seed=1)
    cand = _grid_result(np.full((12, 12), 1.0), right, seed=2)
    won, gain = align.union_decision(start, cand, 0)
    assert not won and gain["n_both"] == 0


def test_a_candidate_that_reads_more_windows_but_is_worse_where_both_read_does_not_beat_the_start():
    left, right = _halves()
    start = _grid_result(np.full((12, 12), 1.0), left, seed=1)
    cand = _grid_result(np.where(left, 9.0, 1.0), np.ones((12, 12), bool), seed=2)
    won, gain = align.union_decision(start, cand, 0)
    assert not won and gain["common_upper_um"] < 0


def test_a_comparison_over_windows_neither_placement_reads_gives_no_bound_and_no_error():
    empty = {"x": np.array([0.0, 160.0]), "y": np.zeros(2), "state": np.full(2, offsets.INCONCLUSIVE), "err": np.full(2, np.nan)}
    gain = offsets.paired_gain(empty, empty, 0)
    assert gain["lower_um"] is None and gain["infinite"] is False
    assert offsets.paired_gain(empty, empty, 0, common=True)["lower_um"] is None
    none = {"x": np.zeros(0), "y": np.zeros(0), "state": np.zeros(0, int), "err": np.zeros(0)}
    assert offsets.paired_gain(none, none, 0)["lower_um"] is None


def test_the_bootstrap_interval_is_the_central_95_percent_not_the_5th_to_95th(monkeypatch):
    from tissuetie import offsets

    n = 40
    recs = {"state": np.full(n, offsets.MEASURED), "err": np.linspace(0.1, 2.0, n), "block": np.arange(n) // 4,
            "reason": [""] * n}
    monkeypatch.setattr(offsets, "boot_stat", lambda *a, **k: np.arange(201, dtype=float))
    monkeypatch.setattr(offsets, "resample_blocks", lambda *a, **k: list(range(201)))
    out = offsets.summarise(recs, (3.0, 28.0))
    assert out["p90_interval_um"] == [5.0, 195.0] and out["median_interval_um"] == [5.0, 195.0]


def test_every_feature_setting_is_read_by_the_package_or_by_the_calibration_detector():
    import dataclasses
    import re
    from pathlib import Path

    from tissuetie.stain import FeatureSettings

    root = Path(__file__).resolve().parents[1]
    text = "\n".join(p.read_text() for folder in ("src", "benchmarks") for p in (root / folder).rglob("*.py")
                     if p.name != "stain.py")
    unused = [f.name for f in dataclasses.fields(FeatureSettings) if not re.search(rf"\.{f.name}\b", text)]
    assert not unused, unused
