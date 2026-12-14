import numpy as np

from tissuetie import align, offsets
from tissuetie.propose.nucleus_density import _peak
from tissuetie.pyramid import PlainImage


def test_a_flat_haematoxylin_profile_is_not_measured():
    img = np.full((1000, 1000, 3), 200, np.uint8)
    pyr = PlainImage(img, 0.5)
    pts = np.random.default_rng(0).uniform(170, 310, (60, 2))
    cc = align.cross_check(pyr, pts, [(160.0, 160.0)], 0, reach_um=40.0)
    assert cc["measured"] is False and cc["sharpness"] < align.CROSS_CHECK_SHARPNESS_MIN


def test_the_peak_of_a_constant_surface_is_the_centre():
    assert _peak(np.zeros((9, 9)), 4) == (0.0, 0.0)
    assert _peak(np.full((9, 9), 3.0), 4) == (0.0, 0.0)


def _tiles(shift, lattice=None, seed=0):
    rng = np.random.default_rng(seed)
    if lattice is None:
        nuc = rng.uniform(-100, 260, (900, 2))
    else:
        g = np.arange(-100.0, 260.0, lattice)
        nuc = np.array([(x, y) for x in g for y in g]) + rng.normal(0, 0.3, (len(g) ** 2, 2))
    inside = nuc[(nuc >= 0).all(axis=1) & (nuc < 160).all(axis=1)]
    return [(nuc, inside - np.asarray(shift, float), 0.0, 0.0)]


def test_an_offset_tried_from_a_start_carries_the_peak_diagnostics():
    res = offsets.window_offset(_tiles((3.0, 2.0)), start=(3.0, 2.0))
    assert res["state"] == offsets.MEASURED
    assert "peak_ratio" in res and "peak_z" in res


def test_an_ambiguous_surface_refuses_an_offset_tried_on_neither_peak():
    tiles = _tiles((0.0, 0.0), lattice=30.0)
    res = offsets.window_offset(tiles, start=(15.0, 15.0))
    assert res["state"] == offsets.INCONCLUSIVE and res["reason"].startswith("Ambiguous")
    assert res["peak_ratio"] > offsets.PEAK_RATIO_MAX


def _recs(values):
    n = len(values)
    xy = np.array([(i * 160.0, 0.0) for i in range(n)])
    off = np.array([[v, 0.0] for v in values])
    units = [{"state": offsets.MEASURED, "offset": (float(v), 0.0), "err": float(v), "n_points": 50, "n_nuclei": 60,
              "matched": 40, "distances": np.ones(5), "windows": [tuple(xy[i])]} for i, v in enumerate(values)]
    return {"x": xy[:, 0], "y": xy[:, 1], "state": np.full(n, offsets.MEASURED), "err": np.array(values, float),
            "offset": off, "unit_of": np.arange(n), "reason": [""] * n, "resolved": np.zeros(n, bool),
            "method": [align.FIRST_READ] * n, "n_points": np.full(n, 50), "block": np.zeros(n, int), "units": units}, xy


def test_a_suspect_window_that_cannot_be_tested_is_no_longer_measured():
    recs, xy = _recs([1.0, 1.0, 1.0, 20.0, 20.0, 20.0])
    tried = align.neighbour_test(recs, [[i] for i in range(6)], [None] * 6, xy)
    assert tried["untested"] == 4
    assert list(recs["state"]) == [offsets.MEASURED, *[offsets.INCONCLUSIVE] * 4, offsets.MEASURED]
    assert [u["state"] for u in recs["units"]][1:5] == [offsets.INCONCLUSIVE] * 4
    assert np.isinf(recs["err"][1:5]).all()


def _read(tier, covered, unread, nucleus, tissue, errors):
    n = len(errors)
    err = np.array(errors, float)
    recs = {"x": (np.arange(n) % 20) * 160.0, "y": (np.arange(n) // 20) * 160.0,
            "state": np.where(np.isfinite(err), offsets.MEASURED, offsets.INCONCLUSIVE), "err": err}
    block = {"measured": True, "covered_share": covered, "inconclusive_share": unread,
             "passed_share_nucleus_level": nucleus, "passed_share_tissue_level": tissue}
    return {"tier": tier, "nucleus": block, "cells": None, "records": {"nucleus": recs}}


def test_a_start_reading_less_but_better_does_not_lose_to_a_candidate_that_reads_more():
    start = _read("tissue_verified", 0.8, 0.2, 0.0, 1.0, [np.inf if i % 5 == 0 else 5.0 for i in range(200)])
    candidate = _read("tissue_verified", 0.96, 0.04, 0.0, 1.0, [np.inf if i % 25 == 0 else 20.0 for i in range(200)])
    keep, gain, steady = align.keep_decision(start, candidate, 0)
    assert not keep and steady and not gain["infinite"]
    better = _read("tissue_verified", 0.96, 0.04, 0.0, 1.0, [np.inf if i % 25 == 0 else 4.0 for i in range(200)])
    assert align.keep_decision(start, better, 0)[0]


def test_the_bound_is_taken_at_the_level_divided_by_the_number_of_rivals():
    assert offsets.bound_tail(1) == 1 - offsets.BOOT_LEVEL
    assert offsets.bound_tail(8) == (1 - offsets.BOOT_LEVEL) / 8
    rng = np.random.default_rng(0)
    rng.normal(0, 1.2, (2, 200))
    start = _read("nucleus_verified", 0.95, 0.0, 1.0, 1.0, list(np.hypot(*rng.normal(0, 1.2, (2, 200)))))
    candidate = _read("nucleus_verified", 0.95, 0.0, 1.0, 1.0, list(np.hypot(*rng.normal(0, 1.2, (2, 200))) * 0.93))
    one = align.keep_decision(start, candidate, 0, rivals=1)
    eight = align.keep_decision(start, candidate, 0, rivals=8)
    assert one[0] and one[1]["lower_um"] > 0
    assert not eight[0] and eight[1]["lower_um"] <= 0
