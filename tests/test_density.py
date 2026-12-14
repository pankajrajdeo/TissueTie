import numpy as np
import pytest
from scipy import fft, ndimage

from tissuetie import threads
from tissuetie.propose import density, run as proposers
from tissuetie.pyramid import PlainImage
from tissuetie.tissue import POROUS, find_tissue

UM = 4.0
SIDE_UM = 6400.0


def _section(seed=3):
    rng = np.random.default_rng(seed)
    n = int(SIDE_UM / UM)
    coarse = ndimage.gaussian_filter(rng.standard_normal((n // 20 + 2, n // 20 + 2)), 1.5)
    field = ndimage.zoom(coarse, 20, order=1)[:n, :n]
    field = (field - field.min()) / (field.max() - field.min())
    yy, xx = np.mgrid[0:n, 0:n]
    wobble = 0.06 * ndimage.zoom(rng.standard_normal((n // 80 + 2, n // 80 + 2)), 80, order=1)[:n, :n]
    tissue = np.hypot((xx - n * 0.45) / (0.30 * n), (yy - n * 0.55) / (0.38 * n)) + wobble < 1.0
    dens = (0.12 + field ** 2) * tissue
    m = 260000
    pts = rng.uniform(0, n * UM, (m, 2))
    ix = np.clip((pts / UM).astype(int), 0, n - 1)
    pts = pts[rng.uniform(0, 1.0, m) < dens[ix[:, 1], ix[:, 0]] * 0.9]
    seeds = np.zeros((n, n), bool)
    p = np.clip((pts / UM).astype(int), 0, n - 1)
    seeds[p[:, 1], p[:, 0]] = True
    nuclei = ndimage.distance_transform_edt(~seeds) * UM <= 5.0
    img = np.empty((n, n, 3), np.uint8)
    img[:] = (244, 243, 241)
    img[tissue] = (228, 140, 185)
    img[nuclei] = (95, 55, 140)
    return img, (p + 0.5) * UM


def _frame(deg, scale, shift, mirror=False):
    a = np.radians(deg)
    m = np.eye(3)
    m[:2, :2] = scale * np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]) @ np.diag([-1.0 if mirror else 1.0, 1.0])
    m[:2, 2] = shift
    return m


def _layer(cells, true, seed=1):
    lay = (np.c_[cells, np.ones(len(cells))] @ np.linalg.inv(true).T)[:, :2]
    return lay + np.random.default_rng(seed).normal(0, 3.0, lay.shape)


def _gap_um(found, layer, true):
    pts = np.c_[layer[::150], np.ones(len(layer[::150]))]
    m = np.asarray(found.transform["matrix"])
    return float(np.median(np.linalg.norm((pts @ m.T)[:, :2] - (pts @ true.T)[:, :2], axis=1)))


@pytest.fixture(scope="module")
def section():
    threads.STATE["threads"] = 4
    img, cells = _section()
    pyr = PlainImage(img, UM)
    return {"img": img, "cells": cells, "pyr": pyr, "tissue": find_tissue(pyr, POROUS)}


def _run(pyr, tissue, layer, start=None, supplied=False):
    return density.candidates(pyr, tissue, layer, {"matrix": (np.eye(3) if start is None else start).tolist()}, start_supplied=supplied)


CASES = {"unplanted": _frame(0, 1.0, (0, 0)), "turn_30": _frame(30, 1.0, (500, -300)), "turn_135": _frame(135, 1.0, (-400, 800)),
         "turn_32_between_grid_steps": _frame(32, 1.0, (100, 50)), "mirror": _frame(0, 1.0, (300, 200), True),
         "mirror_turn_200": _frame(200, 1.0, (-200, 300), True), "shift_400": _frame(0, 1.0, (400, 0)),
         "scale_1.1": _frame(0, 1.1, (-200, 100)), "scale_0.9_turn_60": _frame(60, 0.9, (100, -100))}


@pytest.mark.parametrize("case", sorted(CASES))
def test_a_placement_with_no_start_is_found_for_every_pose_family(section, case):
    true = CASES[case]
    layer = _layer(section["cells"], true)
    found, info = _run(section["pyr"], section["tissue"], layer)
    assert found, info
    assert found[0].name == "density.similarity" and found[0].proposer == "density"
    assert _gap_um(found[0], layer, true) < 25.0, (case, found[0].evidence)


@pytest.mark.parametrize("turn", [0.0, 30.0])
def test_an_h_and_e_cropped_to_seventy_percent_of_the_layer_is_found(section, turn):
    n = section["img"].shape[1]
    x0, x1 = int(0.15 * n), int(0.85 * n)
    pyr = PlainImage(np.ascontiguousarray(section["img"][:, x0:x1]), UM)
    tissue = find_tissue(pyr, POROUS)
    true = _frame(turn, 1.0, (0, 0))
    layer = _layer(section["cells"] - np.array([x0 * UM, 0.0]), true)
    found, info = _run(pyr, tissue, layer)
    assert found, info
    assert _gap_um(found[0], layer, true) < 25.0, found[0].evidence


def test_a_supplied_start_is_searched_around_with_the_identity_frame_too(section):
    true = _frame(0, 1.0, (600, 300))
    layer = _layer(section["cells"], true)
    wrong = _frame(90, 1.0, (0, 0))
    found, info = _run(section["pyr"], section["tissue"], layer, start=wrong, supplied=True)
    assert found and _gap_um(found[0], layer, true) < 25.0, info
    assert found[0].evidence["frame"] in ("identity", "grid")


def test_the_layer_of_another_section_gives_no_candidate(section):
    other_img, other_cells = _section(seed=11)
    layer = _layer(other_cells, _frame(0, 1.0, (0, 0)))
    found, info = _run(section["pyr"], section["tissue"], layer)
    assert not found and "chance" in info["skipped"], info
    assert info["best_coarse_ncc"] <= density.NULL_FACTOR * info["chance_ncc"]


def test_cells_scattered_over_the_layers_own_support_give_no_candidate(section):
    layer = _layer(section["cells"], _frame(0, 1.0, (0, 0)))
    rng = np.random.default_rng(4)
    scattered = rng.uniform(layer.min(0), layer.max(0), layer.shape)
    found, info = _run(section["pyr"], section["tissue"], scattered)
    assert not found, info


def test_the_candidate_states_its_correlation_against_the_chance_level_and_how_far_it_leads(section):
    true = CASES["turn_30"]
    found, info = _run(section["pyr"], section["tissue"], _layer(section["cells"], true))
    ev = found[0].evidence
    assert ev["fine_ncc"] > ev["chance_ncc"] * density.NULL_FACTOR
    assert ev["coarse_um"] == density.COARSE_UM and ev["fine_um"] == density.FINE_UM
    assert info["poses"] >= 2 * len(density.ROTATIONS_DEG) * len(density.SCALES)


def test_the_masked_correlation_equals_the_brute_force_value_at_every_translation():
    rng = np.random.default_rng(0)
    f = ndimage.gaussian_filter(rng.standard_normal((40, 52)), 2.0).astype(np.float32)
    mf = np.zeros(f.shape, bool)
    mf[4:36, 5:47] = True
    g = ndimage.gaussian_filter(rng.standard_normal((18, 22)), 2.0).astype(np.float32)
    mg = np.ones(g.shape, bool)
    mg[:5, :6] = False
    shape = (fft.next_fast_len(40 + 18), fft.next_fast_len(52 + 22))
    fixed = density._Fixed(f, mf, shape)
    best, ty, tx = density._ncc_peak(fixed, g * mg, mg, min(fixed.area, float(mg.sum())))
    want, at = -2.0, None
    fc = np.where(mf, f, 0.0)
    for y in range(-17, 40):
        for x in range(-21, 52):
            sub_f = np.zeros(g.shape)
            sub_m = np.zeros(g.shape, bool)
            ys, xs = slice(max(y, 0), min(y + 18, 40)), slice(max(x, 0), min(x + 22, 52))
            gy, gx = slice(max(-y, 0), max(-y, 0) + ys.stop - ys.start), slice(max(-x, 0), max(-x, 0) + xs.stop - xs.start)
            if ys.stop <= ys.start or xs.stop <= xs.start:
                continue
            sub_f[gy, gx] = fc[ys, xs]
            sub_m[gy, gx] = mf[ys, xs]
            both = sub_m & mg
            if both.sum() < density.OVERLAP_MIN * min(mf.sum(), mg.sum()) or both.sum() < 3:
                continue
            a, b = sub_f[both], g[both]
            if a.std() < 1e-6 or b.std() < 1e-6:
                continue
            r = float(np.corrcoef(a, b)[0, 1])
            if r > want:
                want, at = r, (y, x)
    assert abs(best - want) < 2e-3 and (ty, tx) == at


def _bins(layer, size=8.0):
    ij = np.floor(layer / size).astype(np.int64)
    ij -= ij.min(axis=0)
    flat = ij[:, 1] * (ij[:, 0].max() + 1) + ij[:, 0]
    counts = np.bincount(flat)
    at = np.nonzero(counts)[0]
    return np.stack([at % (ij[:, 0].max() + 1), at // (ij[:, 0].max() + 1)], axis=1) * size + size / 2 + layer.min(axis=0), counts[at].astype(float)


@pytest.mark.parametrize("case", ["turn_30", "mirror", "scale_0.9_turn_60"])
def test_a_bin_layer_weighted_by_its_counts_is_placed(section, case):
    true = CASES[case]
    layer = _layer(section["cells"], true)
    centres, counts = _bins(layer)
    found, info = density.candidates(section["pyr"], section["tissue"], centres, {"matrix": np.eye(3).tolist()}, start_supplied=False,
                                     weights=counts)
    assert found, info
    gap = np.median(np.linalg.norm((np.c_[centres[::40], np.ones(len(centres[::40]))] @ np.asarray(found[0].transform["matrix"]).T)[:, :2]
                                   - (np.c_[centres[::40], np.ones(len(centres[::40]))] @ true.T)[:, :2], axis=1))
    assert gap < 25.0, (case, found[0].evidence)


def test_the_bins_of_another_section_with_their_counts_give_no_candidate(section):
    other_img, other_cells = _section(seed=11)
    centres, counts = _bins(_layer(other_cells, _frame(0, 1.0, (0, 0))))
    found, info = density.candidates(section["pyr"], section["tissue"], centres, {"matrix": np.eye(3).tolist()}, start_supplied=False,
                                     weights=counts)
    assert not found, info


class _T:
    def __init__(self, source="fit", may=True):
        self.start_source, self.may_replace = source, may


@pytest.mark.parametrize("source,tier,features,expected", [
    ("fit", "pending", False, True), ("fit", "pending", True, False), ("supplied", None, True, True),
    ("supplied", "pending", False, True), ("supplied", "tissue_verified", True, False),
    ("fit", "nucleus_verified", False, False), ("supplied", "tissue_verified", False, True)])
def test_the_density_proposer_runs_when_no_features_root_reads_or_a_supplied_start_has_no_tier(source, tier, features, expected, monkeypatch):
    monkeypatch.setattr(density, "REGISTERED", True)
    from tissuetie.propose.base import Candidate

    cands = [Candidate("features.similarity", "image_features", "m", "x", {})] if features else []
    assert proposers._density_applies(_T(source), {"gate": {"tier": tier}}, cands) is expected
    assert not proposers._density_applies(_T(source, may=False), {"gate": {"tier": tier}}, cands)


def test_the_density_proposer_is_not_registered_until_its_guards_pass(monkeypatch):
    assert density.REGISTERED is False
    assert not proposers._density_applies(_T("fit"), {"gate": {"tier": "pending"}}, [])
