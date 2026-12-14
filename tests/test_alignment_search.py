import numpy as np
import pytest
import tifffile
import yaml

from tissuetie import align, frames
from tissuetie.align import apply, measure, qc_image, scale_candidates, search
from tissuetie.pyramid import build_pyramid, open_pyramid
from tissuetie.settings import Settings
from tissuetie.tissue import POROUS, find_tissue
from synthetic_histology import _section_image

UM = 0.5
W, H = 2400, 2200


def _rot(deg: float) -> np.ndarray:
    t = np.deg2rad(deg)
    return np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]])


def _affine(lin, t) -> np.ndarray:
    m = np.eye(3)
    m[:2, :2], m[:2, 2] = lin, t
    return m


@pytest.fixture(scope="module")
def section(tmp_path_factory):
    root = tmp_path_factory.mktemp("align")
    rng = np.random.default_rng(5)
    img, _, cells = _section_image(rng, W, H, UM, (W * UM * 0.4, H * UM * 0.55, 90.0))
    raw = root / "s.tif"
    tifffile.imwrite(raw, img, photometric="rgb", resolution=(1e4 / UM, 1e4 / UM), resolutionunit="CENTIMETER")
    build_pyramid(raw, root / "s.ome.tiff", um_per_px_declared=UM)
    pyr = open_pyramid(root / "s.ome.tiff")
    mask = find_tissue(pyr, POROUS)
    yield {"pyr": pyr, "mask": mask, "cells": cells}
    pyr.close()


def _layer(section, true: np.ndarray, jitter: float = 0.6, seed: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """Layer coordinates of the section's nuclei when TRUE maps layer µm to image µm; cells sit near their nuclei."""
    rng = np.random.default_rng(seed)
    nuclei = apply(np.linalg.inv(true), section["cells"] + rng.normal(0, jitter, section["cells"].shape))
    return nuclei + rng.normal(0, 2.0, nuclei.shape), nuclei


def _run(section, true, start=np.eye(3), scales=(1.0,)):
    xy, nuclei = _layer(section, true)
    first = measure(section["pyr"], apply(start, xy), apply(start, nuclei), section["mask"], pairing="same_section",
                    unit="cells", settings=Settings())
    found = search(section["pyr"], section["mask"], xy, nuclei, start, first["tier"], settings=Settings(),
                   scales=scales)
    return first, found


def _error_um(found: dict, true: np.ndarray, section) -> float:
    ref = apply(np.linalg.inv(true), section["cells"])
    return float(np.median(np.hypot(*(apply(found["transform"], ref) - apply(true, ref)).T)))


CASES = {
    "offset": _affine(np.eye(2), (45.0, -30.0)),
    "flip": _affine(np.diag([-1.0, 1.0]), (W * UM + 20.0, 15.0)),
    "rot90": _affine(_rot(90), (H * UM + 10.0, -25.0)),
    "scale": _affine(1.1 * np.eye(2), (-12.0, 8.0)),
    "flip_rot_scale_offset": _affine(1.1 * _rot(270) @ np.diag([1.0, -1.0]), (30.0, -40.0)),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_search_recovers_frame_errors_and_passes_the_check(section, case):
    true = CASES[case]
    first, found = _run(section, true, scales=scale_candidates(0.55, 0.5))
    assert first["tier"] != "nucleus_verified"
    assert found["kept"], found
    assert found["result"]["tier"] == "nucleus_verified" and found["select"]["tier"] == "nucleus_verified"
    assert found["result"]["measurement"]["windows"] == "report"
    assert found["result"]["nucleus"]["measured"] and not found["result"]["nucleus"]["censored"]
    assert _error_um(found, true, section) < 1.5
    assert found["candidates"] and all({"candidate", "score", "tier"} <= set(c) for c in found["candidates"])


@pytest.fixture(scope="module")
def large(tmp_path_factory):
    root = tmp_path_factory.mktemp("align_large")
    rng = np.random.default_rng(6)
    img, _, cells = _section_image(rng, 3600, 3400, UM, (3600 * UM * 0.4, 3400 * UM * 0.55, 90.0))
    raw = root / "s.tif"
    tifffile.imwrite(raw, img, photometric="rgb", resolution=(1e4 / UM, 1e4 / UM), resolutionunit="CENTIMETER")
    build_pyramid(raw, root / "s.ome.tiff", um_per_px_declared=UM)
    pyr = open_pyramid(root / "s.ome.tiff")
    yield {"pyr": pyr, "mask": find_tissue(pyr, POROUS), "cells": cells}
    pyr.close()


def _bend(xy: np.ndarray, amplitude: float = 8.0, wavelength: float = 1000.0) -> np.ndarray:
    k = 2 * np.pi / wavelength
    return amplitude * np.c_[np.sin(k * xy[:, 1]), np.cos(k * xy[:, 0])]


def test_smooth_deformation_is_recovered_by_a_warp_confirmed_on_held_out_windows(large):
    rng = np.random.default_rng(2)
    img_nuclei = large["cells"] + rng.normal(0, 0.6, large["cells"].shape)
    nuclei = img_nuclei - _bend(img_nuclei)
    xy = nuclei + rng.normal(0, 2.0, nuclei.shape)
    first = measure(large["pyr"], xy, nuclei, large["mask"], pairing="same_section", unit="cells",
                    settings=Settings())
    found = search(large["pyr"], large["mask"], xy, nuclei, np.eye(3), first["tier"], settings=Settings())
    assert first["tier"] != "nucleus_verified"
    rigid = [c for c in found["candidates"] if c["family"] != "warp"]
    assert rigid and all(c["tier"] != "nucleus_verified" for c in rigid)
    assert found["kept"] and found["chosen"].endswith("+warp"), found["candidates"]
    assert found["select"]["tier"] != "pending" and found["result"]["tier"] == "nucleus_verified"
    warp = found["transform"]["warp"]
    assert warp["kind"] == "thin_plate_spline" and len(warp["controls"]) >= 12 and "cv_median_um" in warp["fitted"]
    err = np.hypot(*(apply(found["transform"], nuclei) - img_nuclei).T)
    assert np.median(err) < 1.5
    rec = frames.Frame.from_record(found["transform"], source="fit").to_record()
    assert np.allclose(apply(rec, nuclei[:50]), apply(found["transform"], nuclei[:50]))


def test_unrelated_layer_stays_pending(section):
    rng = np.random.default_rng(9)
    xy = rng.uniform([0, 0], [500, 450], (len(section["cells"]), 2))
    nuclei = xy + rng.normal(0, 2.0, xy.shape)
    first = measure(section["pyr"], xy, nuclei, section["mask"], pairing="same_section", unit="cells",
                    settings=Settings())
    found = search(section["pyr"], section["mask"], xy, nuclei, np.eye(3), first["tier"], settings=Settings())
    assert first["tier"] == "pending"
    assert not (found["kept"] and not found.get("proposed_unverified"))
    assert found["candidates"]
    if found["kept"]:
        assert found["result"]["tier"] == "pending" and "not verified" in found["result"]["measurement"]["reason"]


def test_a_start_that_reaches_a_tier_is_not_replaced_by_an_unverified_proposal(section):
    rng = np.random.default_rng(9)
    xy = rng.uniform([0, 0], [500, 450], (len(section["cells"]), 2))
    nuclei = xy + rng.normal(0, 2.0, xy.shape)
    found = search(section["pyr"], section["mask"], xy, nuclei, np.eye(3), "tissue_verified", settings=Settings())
    assert not found["kept"] and not found.get("proposed_unverified") and found.get("transform") is None


def test_supplied_wrong_frame_is_measured_not_trusted(section):
    true = CASES["offset"]
    wrong = _affine(np.eye(2), (45.0 - 25.0, -30.0))
    xy, nuclei = _layer(section, true)
    r = measure(section["pyr"], apply(wrong, xy), apply(wrong, nuclei), section["mask"], pairing="same_section",
                unit="cells", settings=Settings())
    assert r["tier"] != "nucleus_verified"


def test_qc_image_respects_the_display_policy(section, tmp_path):
    from PIL import Image

    pts = section["cells"]
    shown = np.asarray(Image.open(qc_image(section["pyr"], section["mask"], pts + 30, pts, tmp_path / "a.png",
                                           display=True)))
    hidden = np.asarray(Image.open(qc_image(section["pyr"], section["mask"], pts + 30, pts, tmp_path / "b.png",
                                            display=False)))
    assert shown.shape == hidden.shape
    he_like = lambda a: np.any((a[..., 0] > 200) & (a[..., 1] < 170) & (a[..., 2] > 160))
    assert he_like(shown) and not he_like(hidden)


def test_frames_file_is_strict_and_keeps_the_frame_convention(tmp_path):
    f = frames.Frame(dx_um=3825.0, dy_um=100.0)
    assert np.allclose(apply(f.to_matrix(), [[3900.0, 150.0]]), [[75.0, 50.0]])
    mirrored = frames.Frame(flip="x", swap_axes=True, rotate_deg=90, scale=2.0).to_matrix()
    expected = _affine(2 * _rot(90) @ np.diag([-1.0, 1.0]) @ [[0, 1], [1, 0]], (0, 0))
    assert np.allclose(mirrored, expected)
    land = [[0, 0, 10, 5], [100, 0, 110, 5], [0, 100, 10, 105], [50, 50, 60, 55]]
    assert np.allclose(frames.Frame(landmarks=land).to_matrix(), _affine(np.eye(2), (10, 5)))
    path = tmp_path / "frames.yaml"
    path.write_text(yaml.safe_dump({"units": "um", "frames": {"S1": {"dx_um": 1.0, "n_anchors": 4}}}))
    with pytest.raises(ValueError, match="n_anchors"):
        frames.load(path)
    with pytest.raises(ValueError):
        frames.Frame(dx_um=1.0, matrix=np.eye(3).tolist())
    with pytest.raises(ValueError):
        frames.Frame(matrix=np.eye(3).tolist(), source="manual")
    with pytest.raises(ValueError):
        frames.Correction(landmarks=land[:2])
















def _spy(monkeypatch):
    log = {"measure": [], "shifts": []}
    real_m, real_w = align.measure, align.window_shifts

    def m(pyr, cells, nuclei, tissue, **kw):
        log["measure"].append((kw.get("part"), kw.get("windows", "all"), cells.round(3).tobytes()))
        return real_m(pyr, cells, nuclei, tissue, **kw)

    def w(pyr, pts, tissue, **kw):
        log["shifts"].append((kw.get("part", align.FIT), kw.get("search_um")))
        return real_w(pyr, pts, tissue, **kw)

    monkeypatch.setattr(align, "measure", m)
    monkeypatch.setattr(align, "window_shifts", w)
    return log


def _three_disjoint_sets(log, found, xy, start):
    parts = [p for p, _, _ in log["measure"]]
    assert set(parts) == {align.SELECT, align.REPORT}, parts
    assert parts.count(align.REPORT) == 1 and parts[-1] == align.REPORT
    assert all(p == align.SELECT for p in parts[:-1]) and all(w == "all" for _, w, _ in log["measure"])
    assert log["measure"][-1][2] == apply(found["transform"], xy).round(3).tobytes()
    selected = {log["measure"][i][2] for i in range(len(parts) - 1)}
    assert apply(start, xy).round(3).tobytes() in selected
    assert all(p == align.FIT for p, _ in log["shifts"])
    fit, select, report = (set(align.tissue_windows(MASK[0], p)) for p in (align.FIT, align.SELECT, align.REPORT))
    assert fit and select and report and not (fit & select) and not (fit & report) and not (select & report)


MASK = [None]


def test_candidates_are_fitted_ranked_and_reported_on_three_disjoint_sets_of_windows(section, monkeypatch):
    xy, nuclei = _layer(section, CASES["offset"])
    MASK[0] = section["mask"]
    log = _spy(monkeypatch)
    found = search(section["pyr"], section["mask"], xy, nuclei, np.eye(3), "pending", settings=Settings())
    assert found["kept"] and found["start_select"]["tier"] != "nucleus_verified"
    higher = align.RANK.get(found["select"]["tier"], 0) > align.RANK.get(found["start_select"]["tier"], 0)
    assert higher or found["improvement"]["infinite"] or found["improvement"]["lower_um"] > 0
    assert found["result"]["measurement"]["windows"] == "report"
    _three_disjoint_sets(log, found, xy, np.eye(3))


def test_a_kept_warp_is_fitted_on_one_set_ranked_on_another_and_reported_on_a_third(large, monkeypatch):
    rng = np.random.default_rng(2)
    img_nuclei = large["cells"] + rng.normal(0, 0.6, large["cells"].shape)
    nuclei = img_nuclei - _bend(img_nuclei)
    xy = nuclei + rng.normal(0, 2.0, nuclei.shape)
    MASK[0] = large["mask"]
    log = _spy(monkeypatch)
    found = search(large["pyr"], large["mask"], xy, nuclei, np.eye(3), "tissue_verified", settings=Settings())
    assert found["kept"] and found["chosen"].endswith("+warp")
    warp_fits = [s for s in log["shifts"] if s[1] == align.WARP_SEARCH_UM]
    assert warp_fits
    _three_disjoint_sets(log, found, xy, np.eye(3))


def test_no_warp_is_built_when_the_warp_is_not_allowed(large, monkeypatch):
    rng = np.random.default_rng(2)
    img_nuclei = large["cells"] + rng.normal(0, 0.6, large["cells"].shape)
    nuclei = img_nuclei - _bend(img_nuclei)
    xy = nuclei + rng.normal(0, 2.0, nuclei.shape)
    MASK[0] = large["mask"]
    built = []
    real = align.warp_candidate
    monkeypatch.setattr(align, "warp_candidate", lambda *a, **k: built.append(1) or real(*a, **k))
    found = search(large["pyr"], large["mask"], xy, nuclei, np.eye(3), "tissue_verified", settings=Settings(), allow_warp=False)
    assert not built and not any(c["candidate"].endswith("+warp") for c in found["candidates"])
    assert not (found.get("transform") or {}).get("warp")
    search(large["pyr"], large["mask"], xy, nuclei, np.eye(3), "tissue_verified", settings=Settings())
    assert built


def test_the_same_transform_cannot_change_tier_through_the_search(section, monkeypatch):
    true = CASES["offset"]
    xy, nuclei = _layer(section, true)
    monkeypatch.setattr(align, "refinements", lambda rows: [("translation", np.eye(3))])
    monkeypatch.setattr(align, "coarse_candidates", lambda *a, **k: [])
    monkeypatch.setattr(align, "warp_candidate", lambda *a, **k: None)
    found = search(section["pyr"], section["mask"], xy, nuclei, true, "tissue_verified", settings=Settings())
    assert not found["kept"] and "result" not in found
    nudged = _affine(np.eye(2), (0.2, 0.0)) @ true
    monkeypatch.setattr(align, "refinements", lambda rows: [("translation", _affine(np.eye(2), (0.2, 0.0)))])
    found = search(section["pyr"], section["mask"], xy, nuclei, true, "tissue_verified", settings=Settings())
    assert np.allclose(found["candidates"][0]["transform"]["matrix"], nudged, atol=1e-5)
    assert not found["kept"] and found["start_select"]["tier"] == "nucleus_verified"


def test_a_settled_tier_is_conservative_at_the_bar(section):
    xy, nuclei = _layer(section, np.eye(3), jitter=1.6)
    tight = measure(section["pyr"], xy, nuclei, section["mask"], pairing="same_section", unit="cells",
                    settings=Settings(), settle=True)
    unc = tight["uncertainty"]
    lo, hi = unc["p90_interval_um"]
    assert 0 < unc["windows"] <= len(align.tissue_windows(section["mask"])) and lo <= tight["residual_p90_um"] <= hi
    loose = measure(section["pyr"], xy, nuclei, section["mask"], pairing="same_section", unit="cells",
                    settings=Settings(nucleus_residual_um=tight["residual_p90_um"] + 0.01), settle=True)
    assert loose["tier"] == "tissue_verified" and loose["marginal"] is True


def test_no_warp_is_built_when_no_smoothing_keeps_the_strain_under_the_bound():
    gx, gy = np.meshgrid(np.arange(0, 640, 160.0), np.arange(0, 640, 160.0))
    c = np.c_[gx.ravel(), gy.ravel()]
    rows = np.c_[c, 0.12 * (c[:, 0] - 240.0), np.zeros(len(c)), np.full(len(c), 6.0)]
    assert align.warp_candidate(rows, search_um=40.0) is None


def test_warp_spikes_are_rejected_and_the_field_is_clamped(section):
    from tissuetie.transforms import WarpNeedsApply, guard

    rng = np.random.default_rng(4)
    gx, gy = np.meshgrid(np.arange(80, 1200, 160.0), np.arange(80, 1200, 160.0))
    c = np.c_[gx.ravel(), gy.ravel()]
    d = np.c_[3 * np.sin(c[:, 1] / 400), 3 * np.cos(c[:, 0] / 400)] + rng.normal(0, 0.3, c.shape)
    d[[5, 20, 33]] = [[35.0, -20.0], [-30.0, 28.0], [39.6, 0.0]]
    rows = np.c_[c, d, np.full(len(c), 6.0)]
    warp = align.warp_candidate(rows, search_um=40.0)
    kept = {tuple(p) for p in np.asarray(warp["controls"]).round(3)}
    assert not {tuple(c[i]) for i in (5, 20, 33)} & kept
    assert warp["fitted"]["on_boundary"] == 1 and warp["fitted"]["disagreed_with_neighbours"] == 2
    assert warp["fitted"]["max_strain"] <= align.WARP_MAX_STRAIN
    rec = guard({"matrix": None, "base_matrix": np.eye(3).tolist(), "warp": warp})
    far = np.array([[5000.0, 5000.0], [-900.0, 300.0]])
    assert warp["decay_um"] == align.NEIGHBOUR_RADIUS_UM
    assert np.allclose(apply(rec, far) - far, 0.0)
    inside = rng.uniform(100, 1100, (2000, 2))
    assert np.hypot(*(apply(rec, inside) - inside).T).max() < 6.0
    with pytest.raises(WarpNeedsApply):
        rec["matrix"]
    with pytest.raises(WarpNeedsApply):
        rec.get("matrix")


@pytest.mark.parametrize("bad", [{"matrix": [[float("nan"), 0, 0], [0, 1, 0], [0, 0, 1]]}, {"dx_um": float("inf")},
                                 {"matrix": [[1, 1, 0], [1, 1, 0], [0, 0, 1]]}, {"scale": 0.0}, {"scale": -1.0}])
def test_frames_refuse_non_finite_singular_and_non_positive(bad):
    with pytest.raises(ValueError):
        frames.Frame(**bad)


def test_frames_refuse_duplicate_keys(tmp_path):
    path = tmp_path / "f.yaml"
    path.write_text("units: um\nframes:\n  S1: {dx_um: 1.0}\n  S1: {dx_um: 2.0}\n")
    with pytest.raises(ValueError, match="duplicate"):
        frames.load(path)
    path = tmp_path / "f.json"
    path.write_text('{"units": "um", "frames": {"S1": {"dx_um": 1.0}, "S1": {"dx_um": 2.0}}}')
    with pytest.raises(ValueError, match="duplicate"):
        frames.load(path)




def test_off_tissue_points_take_the_nearest_controls_displacement():
    from tissuetie.transforms import pack_support, warp_field

    gx, gy = np.meshgrid(np.arange(80, 900, 160.0), np.arange(80, 900, 160.0))
    c = np.c_[gx.ravel(), gy.ravel()]
    d = np.c_[4 * np.sin(c[:, 1] / 300), 4 * np.cos(c[:, 0] / 300)]
    support = np.zeros((60, 60), bool)
    support[:, :30] = True
    warp = {"kind": "thin_plate_spline", "controls": c.tolist(), "shifts": d.tolist(), "smoothing": 10.0,
            "support": pack_support(support, 16.0)}
    frames.Warp(**warp)
    rec = {"matrix": None, "base_matrix": np.eye(3).tolist(), "warp": warp}
    on, off = np.array([[200.0, 450.0]]), np.array([[650.0, 450.0]])
    f = warp_field(warp)
    nearest = int(np.argmin(np.hypot(*(c - off[0]).T)))
    assert np.allclose(apply(rec, off) - off, f.at_controls[nearest])
    assert np.allclose(apply(rec, on) - on, f.rbf(on))
    with pytest.raises(ValueError):
        frames.Warp(**{**warp, "support": {"um_per_px": 0.0, "shape": [60, 60], "bits": warp["support"]["bits"]}})


def test_a_warp_moving_many_cells_is_flagged_for_review():
    gx, gy = np.meshgrid(np.arange(80, 900, 160.0), np.arange(80, 900, 160.0))
    c = np.c_[gx.ravel(), gy.ravel()]
    pts = np.random.default_rng(0).uniform(100, 800, (3000, 2))
    calm = np.c_[1.5 * np.sin(c[:, 1] / 300), 1.5 * np.cos(c[:, 0] / 300)]
    for shifts, large in ((calm, False), (10 * calm, True)):
        rec = {"base_matrix": np.eye(3).tolist(),
               "warp": {"kind": "thin_plate_spline", "controls": c.tolist(), "shifts": shifts.tolist(),
                        "smoothing": 10.0}}
        effect = align.warp_effect(rec, pts)
        assert effect["large_warp"] is large and (effect["moved_over_5um_share"] > align.LARGE_WARP_SHARE) is large


def _read(tier, covered, nucleus, tissue, err):
    from tissuetie import offsets

    n = len(err)
    recs = {"x": np.arange(n) * 160.0, "y": np.zeros(n), "state": np.full(n, offsets.MEASURED), "err": np.array(err, float)}
    block = {"measured": True, "covered_share": covered, "passed_share_nucleus_level": nucleus,
             "passed_share_tissue_level": tissue}
    return {"tier": tier, "nucleus": block, "cells": None, "records": {"nucleus": recs}}


def test_a_candidate_that_reaches_a_tier_always_beats_a_start_that_does_not():
    from tissuetie.align import keep_decision

    start = _read("pending", 0.3, 1.0, 1.0, [1.0, 1.0, 1.0])
    candidate = _read("tissue_verified", 0.95, 0.5, 0.92, [4.0, 9.0, 12.0])
    keep, gain, steady = keep_decision(start, candidate, 0)
    assert keep and not steady
    same_tier = _read("pending", 0.95, 0.5, 0.92, [4.0, 9.0, 12.0])
    assert not keep_decision(start, same_tier, 0)[0]


def _bench(n=32):
    from tissuetie import offsets

    return {"x": (np.arange(n) % 8) * 160.0, "y": (np.arange(n) // 8) * 160.0, "state": np.full(n, offsets.MEASURED)}


def _result(name, tier, errors, covered, flex=None):
    n = len(errors)
    recs = {**_bench(n), "err": np.array(errors, float)}
    state = np.where(np.isfinite(recs["err"]), 2, 1)
    recs["state"] = state
    ok = recs["err"][state == 2]
    block = {"measured": tier != "pending", "covered_share": covered, "passed_share_nucleus_level": 1.0,
             "passed_share_tissue_level": 1.0, "observed_p90_um": float(np.percentile(ok, 90)) if len(ok) else None}
    r = {"tier": tier, "nucleus": block, "cells": None, "records": {"nucleus": recs}}
    entry = {"candidate": name, "flexibility": align.flexibility(name), "tier": tier, "score": list(align._score(r))}
    return entry, r


def _pool(*items):
    return [e for e, _ in items], [r for _, r in items]


def test_a_candidate_is_as_flexible_as_the_most_flexible_part_of_its_name():
    assert [align.flexibility(n) for n in ("start+translation", "start+profile_translation", "identity@1+translation",
                                           "features.similarity", "rot90@1+translation", "identity@1.04",
                                           "start+affine", "features.affine+translation", "start+translation+warp",
                                           "features.similarity+affine+warp")] == [0, 0, 0, 1, 1, 1, 2, 2, 3, 3]


def test_a_warp_that_reaches_a_tier_is_not_kept_over_a_translation_it_does_not_beat_by_the_noise():
    rng = np.random.default_rng(1)
    base = rng.uniform(1.0, 3.0, 32)
    other = base - 0.05 + rng.normal(0, 1.0, 32)
    tried, selects = _pool(_result("start+translation", "pending", base, 0.70),
                           _result("start+translation+warp", "tissue_verified", other, 0.85))
    assert tried[1]["score"] > tried[0]["score"]
    assert align.choose_candidate(tried, selects, [0, 1], 0) == 0


def test_a_warp_that_moves_no_cell_beyond_the_nucleus_limit_is_not_preferred_over_its_base_when_neither_reaches_a_tier():
    rng = np.random.default_rng(1)
    base = rng.uniform(6.0, 9.0, 32)
    tried, selects = _pool(_result("start+translation", "pending", base, 0.70),
                           _result("start+translation+warp", "pending", base - 0.8 + rng.normal(0, 0.05, 32), 0.70))
    assert align.choose_candidate(tried, selects, [0, 1], 0) == 1
    tried[1]["warp_moves_um"] = 1.2
    assert align.choose_candidate(tried, selects, [0, 1], 0, limit_um=3.0) == 0
    tried[1]["warp_moves_um"] = 6.0
    assert align.choose_candidate(tried, selects, [0, 1], 0, limit_um=3.0) == 1


def test_a_warp_that_lowers_the_error_by_more_than_the_noise_replaces_the_translation():
    rng = np.random.default_rng(1)
    base = rng.uniform(6.0, 9.0, 32)
    tried, selects = _pool(_result("start+translation", "pending", base, 0.70),
                           _result("start+translation+warp", "tissue_verified", base - 5.0, 0.85))
    assert align.choose_candidate(tried, selects, [0, 1], 0) == 1


def test_an_affine_is_not_kept_over_a_translation_it_does_not_beat_and_a_warp_must_beat_the_one_chosen():
    rng = np.random.default_rng(2)
    base = rng.uniform(1.0, 3.0, 32)
    tried, selects = _pool(_result("start+translation", "pending", base, 0.6),
                           _result("start+affine", "pending", base - 0.04 + rng.normal(0, 1.0, 32), 0.65),
                           _result("start+affine+warp", "pending", base - 0.06 + rng.normal(0, 1.0, 32), 0.7))
    assert align.choose_candidate(tried, selects, [0, 1, 2], 0) == 0


def test_when_no_placement_reads_enough_windows_the_simplest_candidate_from_the_start_is_returned():
    rng = np.random.default_rng(3)
    base = rng.uniform(1.0, 3.0, 32)
    errors = base.copy()
    errors[2:] = np.nan
    far_lower = errors - 2.0
    tried, selects = _pool(_result("features.affine+translation", "pending", far_lower, 0.06),
                           _result("start+translation", "pending", errors, 0.06),
                           _result("start+affine", "pending", far_lower, 0.06))
    assert align.choose_candidate(tried, selects, [0, 1, 2], 0) == 1


def test_a_candidate_that_reads_the_section_replaces_one_that_reads_almost_none_of_it():
    bad = np.full(32, np.nan)
    bad[:3] = 9.0
    good = np.random.default_rng(4).uniform(0.5, 1.5, 32)
    tried, selects = _pool(_result("start+translation", "pending", bad, 0.1),
                           _result("rot180@1+translation", "pending", good, 0.9))
    assert align.choose_candidate(tried, selects, [0, 1], 0) == 1


def test_the_error_comes_before_how_much_is_read_among_candidates_without_a_tier():
    rng = np.random.default_rng(5)
    base = rng.uniform(1.0, 3.0, 32)
    tried, selects = _pool(_result("start+translation", "pending", base, 0.55),
                           _result("start+profile_translation", "pending", base + 8.0, 0.65))
    assert tried[0]["score"] > tried[1]["score"]


def test_a_warp_displaces_nothing_where_no_measured_window_supports_it():
    from tissuetie.transforms import warp_field

    gx, gy = np.meshgrid(np.arange(80, 900, 160.0), np.arange(80, 900, 160.0))
    c = np.c_[gx.ravel(), gy.ravel()]
    d = np.tile([4.0, -3.0], (len(c), 1)) + np.random.default_rng(0).normal(0, 0.2, c.shape)
    warp = {"kind": "thin_plate_spline", "controls": c.tolist(), "shifts": d.tolist(), "smoothing": 10.0,
            "decay_um": align.NEIGHBOUR_RADIUS_UM}
    frames.Warp(**warp)
    rec = {"matrix": None, "base_matrix": np.eye(3).tolist(), "warp": warp}
    at = lambda x: float(np.hypot(*(apply(rec, np.array([[880.0 + x, 880.0]])) - np.array([[880.0 + x, 880.0]]))[0]))
    radius = align.NEIGHBOUR_RADIUS_UM
    assert at(0.0) > 4.0 and at(0.5 * radius) > 4.0
    assert 0.0 < at(0.75 * radius) < at(0.5 * radius)
    assert at(radius) == 0.0 and at(3 * radius) == 0.0
    kept = {"kind": "thin_plate_spline", "controls": c.tolist(), "shifts": d.tolist(), "smoothing": 10.0}
    far = np.array([[3000.0, 800.0]])
    assert np.hypot(*(apply({**rec, "warp": kept}, far) - far)[0]) > 4.0
    assert warp_field(warp) is not warp_field(kept)


def test_a_tier_reached_only_on_the_report_windows_is_not_called_unverified(section, monkeypatch):
    xy, nuclei = _layer(section, CASES["offset"])
    real = align.measure

    def select_never_passes(pyr, cells, nuclei_img, tissue, **kw):
        r = real(pyr, cells, nuclei_img, tissue, **kw)
        return {**r, "tier": "pending"} if kw.get("part") == align.SELECT else r

    monkeypatch.setattr(align, "measure", select_never_passes)
    found = search(section["pyr"], section["mask"], xy, nuclei, np.eye(3), "pending", settings=Settings())
    assert found["kept"] and found["result"]["tier"] != "pending"
    assert not found.get("proposed_unverified")
    assert "no candidate reached a tier" not in (found["result"]["measurement"].get("reason") or "")


def test_two_placements_that_read_the_same_windows_are_chosen_by_the_lower_error_not_by_flexibility():
    rng = np.random.default_rng(6)
    near = rng.uniform(0.5, 1.5, 32)
    far = rng.uniform(14.0, 16.0, 32)
    tried, selects = _pool(_result("start+translation", "pending", far, 0.5),
                           _result("features.similarity+translation", "pending", near, 0.5))
    assert align.choose_candidate(tried, selects, [0, 1], 0) == 1
    chosen, why = align.choose_candidate_why(tried, selects, [0, 1], 0)
    assert chosen == 1 and "lowest error among those that read as many windows" in why


def test_a_placement_that_reads_two_windows_does_not_win_by_being_the_start_when_another_reads_ten():
    rng = np.random.default_rng(7)
    few = np.full(32, np.nan)
    few[:2] = 43.7
    many = np.full(32, np.nan)
    many[:10] = rng.uniform(1.0, 3.4, 10)
    tried, selects = _pool(_result("start+profile_translation", "pending", few, 0.06),
                           _result("features.similarity", "pending", many, 0.31))
    assert align.choose_candidate(tried, selects, [0, 1], 0) == 1
    chosen, why = align.choose_candidate_why(tried, selects, [0, 1], 0)
    assert chosen == 1 and why == "read the most windows"


def test_a_warp_is_never_described_as_the_simpler_candidate(section):
    tried, selects = _pool(_result("features.similarity+warp", "pending", np.random.default_rng(1).uniform(1.0, 2.0, 32), 0.5))
    chosen, why = align.choose_candidate_why(tried, selects, [0], 0)
    assert chosen == 0 and "simpl" not in why.replace("the simplest candidate", "")


def _supplied_search(section, true, start):
    xy, nuclei = _layer(section, true)
    settings = Settings(window_covered_share_min=1.01)
    first = measure(section["pyr"], apply(start, xy), apply(start, nuclei), section["mask"], pairing="same_section",
                    unit="cells", settings=settings)
    seed = [("features.similarity", "similarity", {"matrix": true.tolist()})]
    return first, search(section["pyr"], section["mask"], xy, nuclei, start, first["tier"], settings=settings,
                         start_supplied=True, extra_seeds=seed)


def _about_centre(deg, scale):
    centre = np.array([W * UM / 2, H * UM / 2])
    lin = scale * _rot(deg)
    return _affine(lin, centre - lin @ centre)


@pytest.mark.parametrize("name,start_of", [
    ("4 degrees and 4 percent", lambda true: _about_centre(4, 1.04) @ true),
    ("10 degrees and 10 percent", lambda true: _about_centre(10, 1.1) @ true),
    ("a mirror", lambda true: _about_centre(0, 1.0) @ _affine(np.diag([-1.0, 1.0]), (W * UM, 0)) @ true),
    ("a millimetre off", lambda true: _affine(np.eye(2), (1000.0, 0.0)) @ true),
])
def test_a_supplied_frame_that_reads_a_third_of_the_windows_of_a_candidate_is_set_aside(section, name, start_of):
    true = CASES["offset"]
    first, found = _supplied_search(section, true, start_of(true))
    assert found["kept"] and _error_um(found, true, section) < 1.0
    aside = found["supplied_set_aside"]
    assert aside["reads_supplied"] < aside["reads_candidate"] / 3
    said = found["result"]["measurement"]["reason"]
    assert "supplied frame was set aside" in said and "reads" in said
    assert found["proposed_unverified"] and found["result"]["tier"] == "pending"


def test_a_supplied_frame_that_reads_well_is_not_set_aside(section):
    true = CASES["offset"]
    first, found = _supplied_search(section, true, true)
    assert "supplied_set_aside" not in found


def test_a_supplied_frame_that_reads_half_the_windows_does_not_cost_the_placement(section):
    true = CASES["offset"]
    first, found = _supplied_search(section, true, _about_centre(3, 1.03) @ true)
    assert 0.3 < first["measurement"]["covered_share"] < 0.8
    assert found["kept"] and found.get("transform") is not None and _error_um(found, true, section) < 1.0


@pytest.mark.parametrize("offset", [(300.0, 100.0), (0.0, 0.0)])
def test_a_start_far_off_never_wins_over_a_features_placement_by_being_simpler(section, offset):
    true = _about_centre(7, 1.0) @ CASES["offset"]
    xy, nuclei = _layer(section, true)
    start = _affine(np.eye(2), offset)
    settings = Settings(window_covered_share_min=1.01)
    seed = [("features.similarity", "similarity", {"matrix": true.tolist()})]
    found = search(section["pyr"], section["mask"], xy, nuclei, start, "pending", settings=settings, extra_seeds=seed)
    assert found["kept"] and found["proposed_unverified"]
    assert found["chosen"].split("+")[0] == "features.similarity" and _error_um(found, true, section) < 2.0
    assert "read the most windows" in found["result"]["measurement"]["reason"] or "lowest error" in found["result"]["measurement"]["reason"]


@pytest.fixture(scope="module")
def wide_section(tmp_path_factory):
    root = tmp_path_factory.mktemp("wide")
    rng = np.random.default_rng(7)
    width, height = 4400, 3800
    img, _, cells = _section_image(rng, width, height, UM, (width * UM * 0.4, height * UM * 0.55, 90.0))
    raw = root / "s.tif"
    tifffile.imwrite(raw, img, photometric="rgb", resolution=(1e4 / UM, 1e4 / UM), resolutionunit="CENTIMETER")
    build_pyramid(raw, root / "s.ome.tiff", um_per_px_declared=UM)
    pyr = open_pyramid(root / "s.ome.tiff")
    yield {"pyr": pyr, "mask": find_tissue(pyr, POROUS), "cells": cells}
    pyr.close()


def _polish(section, true, start):
    from tissuetie import polish

    xy, nuclei = _layer(section, true)
    return polish.polish(section["pyr"], section["mask"], xy, nuclei, {"matrix": start.tolist()}, settings=Settings(),
                         pairing="same_section", unit="cells"), xy


def _placement_error(section, true, record, xy):
    ref = apply(np.linalg.inv(true), section["cells"])
    from tissuetie.transforms import apply_transform

    return float(np.median(np.hypot(*(apply_transform(record, ref) - apply(true, ref)).T)))


def test_a_transform_that_verifies_but_sits_a_little_off_is_polished_from_the_fit_windows(wide_section):
    true = CASES["offset"]
    start = _about_centre(0.0, 1.0005) @ _affine(np.eye(2), (0.6, -0.4)) @ true
    xy, nuclei = _layer(wide_section, true)
    first = measure(wide_section["pyr"], apply(start, xy), apply(start, nuclei), wide_section["mask"], pairing="same_section",
                    unit="cells", settings=Settings())
    assert first["tier"] == "nucleus_verified"
    found, _ = _polish(wide_section, true, start)
    assert found is not None and found["result"]["tier"] == "nucleus_verified"
    before = _placement_error(wide_section, true, {"matrix": start.tolist()}, xy)
    after = _placement_error(wide_section, true, found["transform"], xy)
    assert before > 0.5 and after < 0.2, (before, after)
    block = found["polish"]
    assert block["rounds"] and block["root"]["scale"] != block["polished"]["scale"] or block["rounds"][0]["family"] == "translation"


def test_a_perfect_start_is_left_unchanged_by_the_polish(wide_section):
    true = CASES["offset"]
    found, _ = _polish(wide_section, true, true)
    assert found is None or found["polish"]["rounds"][0]["max_displacement_um"] < 0.3


def test_two_roots_that_differ_by_a_hundredth_of_a_degree_polish_to_the_same_placement(wide_section):
    true = CASES["offset"]
    xy, _ = _layer(wide_section, true)
    a, _ = _polish(wide_section, true, _about_centre(0.02, 1.0002) @ _affine(np.eye(2), (0.5, 0.2)) @ true)
    b, _ = _polish(wide_section, true, _about_centre(-0.02, 0.9998) @ _affine(np.eye(2), (-0.4, 0.3)) @ true)
    assert a is not None and b is not None
    ref = apply(np.linalg.inv(true), wide_section["cells"])
    from tissuetie.transforms import apply_transform

    gap = np.hypot(*(apply_transform(a["transform"], ref) - apply_transform(b["transform"], ref)).T)
    assert float(np.median(gap)) < 0.1


def _nothing_fits(monkeypatch, observed, covered):
    real = align.measure

    def fake(pyr, cells, nuclei, tissue, **kw):
        r = real(pyr, cells, nuclei, tissue, **kw)
        block = {**(r.get("nucleus") or r.get("cells") or {}), "measured": False, "covered_share": covered,
                 "observed_p90_um": observed}
        return {**r, "tier": "pending", "nucleus": block}

    monkeypatch.setattr(align, "measure", fake)
    monkeypatch.setattr(align, "keep_decision", lambda *a, **k: (False, None, True))


def test_when_nothing_fits_the_start_stays_and_the_sentence_says_no_candidate_fits(section, monkeypatch):
    true = CASES["offset"]
    xy, nuclei = _layer(section, true)
    _nothing_fits(monkeypatch, 41.0, 0.3)
    found = search(section["pyr"], section["mask"], xy, nuclei, true, "pending", settings=Settings(), start_supplied=True,
                   extra_seeds=[("features.similarity", "similarity", {"matrix": true.tolist()})])
    assert not found["kept"] and "supplied_set_aside" not in found
    assert found["no_fit"] == "No candidate fits this section: the best reads 30% of the windows at 41 um; the supplied frame stays, unverified."
    assert found["start_reads"]["observed_p90_um"] == 41.0 and found["proposal_reads"]["covered_share"] == 0.3


def _reads_by_frame(monkeypatch, start_cells, start_covered, other_covered, observed):
    real = align.measure

    def fake(pyr, cells, nuclei, tissue, **kw):
        r = real(pyr, cells, nuclei, tissue, **kw)
        covered = start_covered if np.allclose(cells, start_cells) else other_covered
        block = {**(r.get("nucleus") or r.get("cells") or {}), "measured": False, "covered_share": covered,
                 "observed_p90_um": observed}
        return {**r, "tier": "pending", "nucleus": block}

    monkeypatch.setattr(align, "measure", fake)
    monkeypatch.setattr(align, "keep_decision", lambda *a, **k: (False, None, True))
    monkeypatch.setattr(align, "union_decision", lambda *a, **k: (False, {}))


def test_an_unsupplied_start_that_reads_about_as_much_as_every_candidate_stays_and_the_sentence_says_no_candidate_fits(section, monkeypatch):
    true = CASES["offset"]
    start = _affine(np.eye(2), (900.0, 0.0)) @ true
    xy, nuclei = _layer(section, true)
    _reads_by_frame(monkeypatch, apply(start, xy), 0.2, 0.45, 41.0)
    found = search(section["pyr"], section["mask"], xy, nuclei, start, "pending", settings=Settings(),
                   extra_seeds=[("features.similarity", "similarity", {"matrix": true.tolist()})])
    assert not found["kept"] and "start_set_aside" not in found
    assert found["no_fit"] == "No candidate fits this section: the best reads 45% of the windows at 41 um; the start frame stays, unverified."
    assert found["start_reads"]["covered_share"] == 0.2 and found["proposal_reads"]["covered_share"] == 0.45


def test_an_unsupplied_start_that_reads_under_a_third_of_what_a_candidate_reads_is_displaced(section, monkeypatch):
    true = CASES["offset"]
    start = _affine(np.eye(2), (900.0, 0.0)) @ true
    xy, nuclei = _layer(section, true)
    _reads_by_frame(monkeypatch, apply(start, xy), 0.05, 0.45, 41.0)
    found = search(section["pyr"], section["mask"], xy, nuclei, start, "pending", settings=Settings(),
                   extra_seeds=[("features.similarity", "similarity", {"matrix": true.tolist()})])
    assert found["kept"] and found["proposed_unverified"]
    aside = found["start_set_aside"]
    assert aside["reads_start"] < aside["reads_candidate"] / 3 and "supplied_set_aside" not in found
    said = found["result"]["measurement"]["reason"]
    assert "start frame was set aside" in said and "no placement fits this section" in said


def _records_by_frame(monkeypatch, start_cells, start_errs, rival_errs, n=12):
    real = align.measure
    g = np.arange(n) * 160.0
    x, y = np.meshgrid(g, g)

    def recs(errs, seed):
        errs = np.asarray(errs, float).ravel()
        noise = np.random.default_rng(seed).normal(0, 0.3, errs.size)
        state = np.where(np.isfinite(errs), 2, 0)
        return {"x": x.ravel(), "y": y.ravel(), "state": state, "err": errs + noise}

    def fake(pyr, cells, nuclei, tissue, **kw):
        r = real(pyr, cells, nuclei, tissue, **kw)
        mine = start_errs if np.allclose(cells, start_cells) else rival_errs
        read = float(np.isfinite(np.asarray(mine, float)).mean())
        block = {**(r.get("nucleus") or r.get("cells") or {}), "measured": False, "covered_share": read, "observed_p90_um": 41.0}
        return {**r, "tier": "pending", "nucleus": block, "records": {"nucleus": recs(mine, 1)}}

    monkeypatch.setattr(align, "measure", fake)


def _shifted(value, n=12):
    col = np.tile(np.arange(n), (n, 1))
    return np.where((col >= n // 12) & (col < n * 10 // 12), value, np.nan)


def _half(left, right, n=12):
    col = np.tile(np.arange(n), (n, 1))
    return np.where(col < n // 2, left, right)


def test_an_unsupplied_start_that_reads_a_quarter_less_of_the_section_than_a_candidate_with_equal_errors_where_both_read_is_displaced_by_the_union_comparison(section, monkeypatch):
    true = CASES["offset"]
    start = _affine(np.eye(2), (900.0, 0.0)) @ true
    xy, nuclei = _layer(section, true)
    _records_by_frame(monkeypatch, apply(start, xy), _half(1.0, np.nan, 24), _shifted(1.0, 24), n=24)
    found = search(section["pyr"], section["mask"], xy, nuclei, start, "pending", settings=Settings(),
                   extra_seeds=[("features.similarity", "similarity", {"matrix": true.tolist()})])
    aside = found["start_set_aside"]
    assert found["kept"] and aside["cause"].startswith("the union comparison")
    assert found["union_comparison"]["lower_um"] > 0 and aside["reads_candidate"] - aside["reads_start"] < 1 / 3


def test_an_unsupplied_start_stays_when_the_candidate_reads_other_windows_with_the_same_errors(section, monkeypatch):
    true = CASES["offset"]
    start = _affine(np.eye(2), (900.0, 0.0)) @ true
    xy, nuclei = _layer(section, true)
    _records_by_frame(monkeypatch, apply(start, xy), _half(1.0, np.nan), _half(np.nan, 1.0))
    found = search(section["pyr"], section["mask"], xy, nuclei, start, "pending", settings=Settings(),
                   extra_seeds=[("features.similarity", "similarity", {"matrix": true.tolist()})])
    assert not found["kept"] and "start_set_aside" not in found


def test_an_unsupplied_start_stays_when_the_candidate_reads_more_windows_but_is_worse_where_both_read(section, monkeypatch):
    true = CASES["offset"]
    start = _affine(np.eye(2), (900.0, 0.0)) @ true
    xy, nuclei = _layer(section, true)
    _records_by_frame(monkeypatch, apply(start, xy), _half(1.0, np.nan), np.where(np.tile(np.arange(12), (12, 1)) < 6, 9.0, np.where(np.tile(np.arange(12), (12, 1)) < 8, 1.0, np.nan)))
    found = search(section["pyr"], section["mask"], xy, nuclei, start, "pending", settings=Settings(),
                   extra_seeds=[("features.similarity", "similarity", {"matrix": true.tolist()})])
    assert not found["kept"] and "start_set_aside" not in found
