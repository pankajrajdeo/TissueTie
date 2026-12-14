import dataclasses
import json

import cv2
import numpy as np
import pytest

from tissuetie import keypoints as kp
from tissuetie.propose import entry, pieces
from tissuetie.propose import image_features as feat
from tissuetie.propose import run as proposers
from tissuetie.project import transform_document
from tissuetie.propose.base import Reference
from tissuetie.settings import Settings
from synthetic_registration import H, UM, W, affine, make_slide, mirror, render_reference, rot, spot_layer

CASES = {
    "offset": affine(np.eye(2), (45.0, -30.0)),
    "flip": mirror(W * UM),
    "rot90": affine(rot(90), (H * UM, 0.0)),
    "rot270_scale": affine(1.04 * rot(270), (0.0, W * UM)),
}


@pytest.fixture(scope="module")
def slide(tmp_path_factory):
    s = make_slide(tmp_path_factory.mktemp("proposers"))
    yield s
    s["pyr"].close()


def _task(slide, true, ref_img, origin, ref_um=2.0, kind="brightfield", settings=None, pairing="same_section",
          xy=None, start=None, **kw):
    xy = spot_layer(slide, true) if xy is None else xy
    ref = Reference(ref_img, ref_um, kind, origin, "synthetic")
    t = proposers.Task(slide["pyr"], slide["mask"], xy, None, start or {"matrix": np.eye(3).tolist()}, "fit", pairing,
                       "spots", settings or Settings(), reference=ref, **kw)
    return t


def _error_um(found: dict, true: np.ndarray, xy: np.ndarray) -> float:
    from tissuetie.transforms import apply_transform

    got = apply_transform(found["transform"], xy)
    want = xy @ true[:2, :2].T + true[:2, 2]
    return float(np.median(np.hypot(*(got - want).T)))


@pytest.mark.parametrize("source", ["supplied", "fit"])
def test_a_footprint_guess_replaces_only_a_start_that_is_not_supplied(slide, source):
    xy = spot_layer(slide, CASES["flip"])
    xy = xy + np.random.default_rng(3).normal(0, 60.0, xy.shape)
    t = proposers.Task(slide["pyr"], slide["mask"], xy, None, {"matrix": np.eye(3).tolist()}, source, "same_section",
                       "spots", Settings())
    out = proposers.run(t)
    if source == "supplied":
        assert not out["kept"] and not out.get("proposed_unverified") and out["source"] == "supplied"
    else:
        assert out["kept"] and out["proposed_unverified"], out["candidates"]


def test_the_candidates_of_a_section_without_a_reference_image_each_state_what_differs(slide):
    from tissuetie.serve.pairs import candidates

    xy = spot_layer(slide, CASES["flip"])
    xy = xy + np.random.default_rng(3).normal(0, 60.0, xy.shape)
    t = proposers.Task(slide["pyr"], slide["mask"], xy, None, {"matrix": np.eye(3).tolist()}, "fit", "same_section",
                       "spots", Settings())
    out = proposers.run(t)
    labelled = candidates({"candidates": out["candidates"]}, {})
    footprint = [c for c in labelled if c["proposer"] == "footprint"]
    assert len(footprint) > 2
    labels = [c["label"] for c in footprint]
    assert len(set(labels)) == len(labels), labels
    assert all("orientation" in x and "footprint" in x.lower() for x in labels), labels


@pytest.mark.parametrize("case", sorted(CASES))
def test_a_reference_in_a_flipped_turned_or_shifted_frame_is_found_and_verified(slide, case):
    true = CASES[case]
    ref, origin = render_reference(slide, true)
    t = _task(slide, true, ref, origin)
    out = proposers.run(t)
    assert out["first"]["tier"] == "pending"
    assert out["kept"] and out["proposer"] == "image_features", (out["notes"], out["keypoints"])
    if case != "rot270_scale":
        assert out["result"]["tier"] == "tissue_verified"
        assert out["result"]["measurement"]["passed_share"] >= kp.PASSED_SHARE_MIN
    assert out["result"]["landmarks"] == "image keypoints"
    assert _error_um(out, true, t.layer_xy) < 1.5
    unseen = out["keypoints"]["kept"]
    assert unseen["measured"] and unseen["unseen_p90_um"] < 5 and unseen["n_unseen"] >= kp.MIN_KEYPOINTS
    assert out["needs_review"] == (["pixel_size"] if case == "rot270_scale" else [])
    assert out["result"]["measurement"]["windows"] == "report"


def test_the_tier_is_tissue_verified_never_nucleus_verified_from_keypoints(slide):
    true = CASES["offset"]
    ref, origin = render_reference(slide, true)
    out = proposers.run(_task(slide, true, ref, origin, pairing="serial_section"))
    assert out["result"]["tier"] == "tissue_verified" and out["result"]["nucleus"] is None


def test_a_reference_and_an_image_of_different_pixel_sizes_are_matched(tmp_path):
    coarse = make_slide(tmp_path, seed=7, um=0.795)
    try:
        true = affine(np.eye(2), (30.0, 18.0))
        ref, origin = render_reference(coarse, true, ref_um=2.0)
        t = _task(coarse, true, ref, origin, ref_um=2.0)
        out = proposers.run(t)
        assert out["kept"] and out["keypoints"]["kept"]["unseen_p90_um"] < 28.0
        assert _error_um(out, true, t.layer_xy) < 2.0
        assert out["evidence"]["image_features"]["work_um_per_px"] >= 2.0
    finally:
        coarse["pyr"].close()


def test_a_reference_that_covers_only_part_of_the_tissue_places_every_spot_and_reports_what_it_covers(slide):
    true = CASES["offset"]
    ref, origin = render_reference(slide, true, crop=(120.0, 100.0, 560.0, 600.0))
    t = _task(slide, true, ref, origin)
    out = proposers.run(t)
    assert out["kept"] and _error_um(out, true, t.layer_xy) < 2.0
    m = out["result"]["measurement"]
    assert out["result"]["tier"] != "nucleus_verified"
    assert m["covered_share"] is not None and m["passed_share"] is not None and m["windows"] == "report"


def test_an_inverted_fluorescence_reference_is_matched_to_the_haematoxylin_channel(slide):
    true = CASES["flip"]
    ref, origin = render_reference(slide, true, grey=True, invert=True)
    t = _task(slide, true, ref, origin, kind="fluorescence")
    out = proposers.run(t)
    assert out["kept"], (out["notes"], out["evidence"])
    assert out["keypoints"]["kept"]["unseen_p90_um"] < 28.0
    assert _error_um(out, true, t.layer_xy) < 2.5
    assert out["evidence"]["image_features"]["polarity"] in ("as given", "inverted")


@pytest.mark.xfail(int(cv2.__version__.split(".")[0]) >= 5, strict=False,
                   reason="known issue with OpenCV 5: the non-rigid refinement is not chosen on this synthetic deformation and the image-feature placement is kept (docs/INSTALL.md)")
def test_a_smooth_deformation_is_refined_into_a_warp_that_passes_a_stricter_bar(slide):
    true = affine(np.eye(2), (30.0, -20.0))
    ref, origin = render_reference(slide, true, smooth_warp=(10.0, 800.0))
    strict = dataclasses.replace(Settings(), tissue_residual_um=6.0)
    t = _task(slide, true, ref, origin, settings=strict, pairing="serial_section")
    out = proposers.run(t)
    names = {c["name"]: c for c in out["candidates"]}
    assert names["features.affine"]["tier"] == "pending" and names["features.affine"]["residual_p90_um"] > 6.0
    assert out["kept"] and out["proposer"].endswith("elastic")
    assert out["transform"].get("warp") and out["result"]["tier"] == "tissue_verified"
    assert out["result"]["residual_p90_um"] < names["features.affine"]["residual_p90_um"]
    assert out["transform"]["warp"]["fitted"]["max_strain"] <= 0.1
    assert "large_warp" in out["needs_review"]


def test_a_reference_of_another_section_is_never_kept_over_many_pairs(tmp_path):
    true = affine(np.eye(2), (20.0, 10.0))
    false_passes, tried = 0, 8
    for seed in range(tried):
        a = make_slide(tmp_path, seed=100 + 2 * seed)
        b = make_slide(tmp_path, seed=101 + 2 * seed, lesion=(300.0, 250.0, 70.0))
        try:
            ref, origin = render_reference(a, true)
            out = proposers.run(_task(b, true, ref, origin))
            false_passes += int((out["kept"] and not out.get("proposed_unverified")) or out["result"]["tier"] != "pending")
        finally:
            a["pyr"].close()
            b["pyr"].close()
    assert false_passes == 0, f"{false_passes} of {tried} unrelated pairs passed"


SHUFFLES = ((2, 2), (3, 3), (4, 1), (4, 3), (4, 5))


def _shuffled(image, n, seed):
    h, w = image.shape[:2]
    hs, ws = h // n, w // n
    blocks = [(i, j) for i in range(n) for j in range(n)]
    out = image.copy()
    for (i, j), p in zip(blocks, np.random.default_rng(seed).permutation(len(blocks))):
        pi, pj = blocks[p]
        out[i * hs:(i + 1) * hs, j * ws:(j + 1) * ws] = image[pi * hs:(pi + 1) * hs, pj * ws:(pj + 1) * ws]
    return out


def test_a_reference_whose_blocks_are_shuffled_never_passes_with_a_transform_that_is_wrong_for_the_spots(slide):
    from tissuetie.transforms import apply_transform

    true = affine(np.eye(2), (20.0, 10.0))
    ref, origin = render_reference(slide, true)
    xy = spot_layer(slide, true)
    want = xy @ true[:2, :2].T + true[:2, 2]
    false_passes = 0
    for n, seed in SHUFFLES:
        out = proposers.run(_task(slide, true, _shuffled(ref, n, seed), origin, xy=xy))
        wrong = float(np.percentile(np.hypot(*(apply_transform(out["transform"], xy) - want).T), 90)) > 28.0
        false_passes += int(wrong and out["result"]["tier"] != "pending")
    assert false_passes == 0, f"{false_passes} of {len(SHUFFLES)} shuffled references passed with a wrong transform"


def test_a_slide_with_two_pieces_is_split_and_each_section_is_fitted_inside_its_own_piece(tmp_path):
    left = make_slide(tmp_path, seed=21)
    right = make_slide(tmp_path, seed=22, lesion=(300.0, 250.0, 70.0))
    gap = np.full((H, 2000, 3), 244, np.uint8)
    composite_img = np.concatenate([left["image"], gap, right["image"]], axis=1)
    import tifffile

    from tissuetie.pyramid import build_pyramid, open_pyramid
    from tissuetie.tissue import POROUS, find_tissue

    raw = tmp_path / "two.tif"
    tifffile.imwrite(raw, composite_img, photometric="rgb", resolution=(1e4 / UM, 1e4 / UM), resolutionunit="CENTIMETER")
    build_pyramid(raw, tmp_path / "two.ome.tiff", um_per_px_declared=UM)
    pyr = open_pyramid(tmp_path / "two.ome.tiff")
    try:
        slide = {"pyr": pyr, "mask": find_tissue(pyr, POROUS), "image": composite_img, "um": UM}
        offset = (W + 2000) * UM
        true_left = affine(np.eye(2), (0.0, 0.0))
        true_right = affine(np.eye(2), (offset, 0.0))
        refs, feet = {}, {}
        for name, true, box in (("left", true_left, (0, 0, W * UM, H * UM)),
                                ("right", true_right, (offset, 0, offset + W * UM, H * UM))):
            img, origin = render_reference(slide, true, crop=box)
            refs[name] = Reference(img, 2.0, "brightfield", origin, name)
            feet[name] = spot_layer(slide, true, pitch=30.0, region=box)
        found = pieces.propose_for_pieces(pyr, slide["mask"], refs, feet)
        assert len(found["pieces"]) == 2
        assert {a["piece"] for a in found["assignment"]["assigned"].values()} == {0, 1}
        for name, true in (("left", true_left), ("right", true_right)):
            best = min(found["candidates"][name], key=lambda c: c.evidence["fit_residual_p90_um"])
            m = np.asarray(best.transform["matrix"])
            pts = feet[name][::10]
            err = np.median(np.hypot(*((pts @ m[:2, :2].T + m[:2, 2]) - (pts @ true[:2, :2].T + true[:2, 2])).T))
            assert err < 2.0, (name, err)
    finally:
        pyr.close()
        left["pyr"].close()
        right["pyr"].close()


def test_the_keypoint_residual_ignores_wrong_matches_and_reads_the_unseen_half(slide):
    rng = np.random.default_rng(3)
    n = 600
    layer = rng.uniform(100, 700, (n, 2))
    true = affine(1.02 * rot(5), (12.0, -7.0))
    image = layer @ true[:2, :2].T + true[:2, 2] + rng.normal(0, 0.4, (n, 2))
    bad = rng.random(n) < 0.3
    image[bad] = rng.uniform(100, 700, (int(bad.sum()), 2))
    m = feat.Matches(layer, image, "identity", 1.0, "as given", 2.0)
    record = {"matrix": true.tolist()}
    cons = kp.consensus(m, record)
    assert cons is not None and abs(int(cons.unseen.sum()) - int((~bad & (m.colour == 1)).sum())) < 0.1 * n
    read = kp.read(record, m, cons, limit_um=28.0)
    assert read["measured"] and read["unseen_p90_um"] < 1.2 and read["tier"] == "tissue_verified"
    off = {"matrix": affine(true[:2, :2], true[:2, 2] + [40.0, 0.0]).tolist()}
    wrong = kp.read(off, m, cons, limit_um=28.0)
    assert wrong["tier"] == "pending" and wrong["unseen_p90_um"] > 35
    assert kp.beats(wrong, read)[0] and not kp.beats(read, wrong)[0]


def test_matches_in_a_few_windows_do_not_measure_a_section_that_has_many():
    rng = np.random.default_rng(6)
    layer = rng.uniform(100, 500, (400, 2))
    true = affine(rot(3), (5.0, 5.0))
    image = layer @ true[:2, :2].T + true[:2, 2] + rng.normal(0, 0.3, (400, 2))
    m = feat.Matches(layer, image, "identity", 1.0, "as given", 2.0)
    record = {"matrix": true.tolist()}
    cons = kp.consensus(m, record)
    elsewhere = rng.uniform(1500, 2500, (300, 2))
    wide = kp.read(record, m, cons, limit_um=28.0, layer_points=np.vstack([elsewhere, layer[:30]]))
    here = kp.read(record, m, cons, limit_um=28.0, layer_points=layer)
    assert wide["covered_share"] < kp.COVERED_SHARE_MIN and wide["tier"] == "pending"
    assert here["measured"] is True and here["tier"] == "tissue_verified" and here["passed_share"] >= kp.PASSED_SHARE_MIN


def test_too_few_matches_are_not_a_measurement():
    rng = np.random.default_rng(4)
    layer = rng.uniform(0, 500, (12, 2))
    m = feat.Matches(layer, layer + 5.0, "identity", 1.0, "as given", 2.0)
    assert kp.consensus(m, {"matrix": affine(np.eye(2), (5.0, 5.0)).tolist()}) is None












def test_the_python_entry_point_aligns_from_plain_arguments(slide):
    true = CASES["flip"]
    ref, origin = render_reference(slide, true)
    xy = spot_layer(slide, true)
    out = entry.align(xy, ref, slide["path"], reference_um_per_px=2.0, pairing="serial_section", elastic=False)
    assert out["kept"] and out["result"]["tier"] == "tissue_verified"
    assert json.loads(entry.to_json(out))["result"]["tier"] == "tissue_verified"



R, C, T = 3250.0, np.array([3500.0, 3500.0]), np.array([800.0, 600.0])


def _lattice(pitch=100.0):
    pts = []
    for r, y in enumerate(np.arange(0, 2 * R, pitch * np.sqrt(3) / 2)):
        for x in np.arange((r % 2) * pitch / 2, 2 * R, pitch):
            pts.append((x + C[0] - R, y + C[1] - R))
    p = np.array(pts)
    return p[np.hypot(*(p - C).T) < R]


def _matches(rng, n=16000, shift=(0.0, 0.0), scale=1.0, keep=None, block=None):
    L = C + rng.uniform(-R, R, (n * 3, 2))
    L = L[np.hypot(*(L - C).T) < R][:n]
    if keep is not None:
        L = L[keep(L)]
    img = L + T + rng.normal(0, 1.5, L.shape)
    if block is not None:
        mask, d = block
        img[mask(L)] += d
    bad = rng.random(len(L)) < 0.3
    img[bad] = L[bad] + T + rng.uniform(-800, 800, (int(bad.sum()), 2))
    return feat.Matches(L * scale + np.asarray(shift), img, "identity", 1.0, "as given", 2.0)


def _read_matches(m, layer, **kw):
    cands = feat.fit_candidates(m, 0)
    anchor = max(cands, key=lambda c: (c.evidence["n_inliers"], -c.evidence["fit_residual_p90_um"]))
    cons = kp.consensus(m, anchor.transform)
    return kp.read(anchor.transform, m, cons, limit_um=28.0, layer_points=layer, **kw)


def test_a_correct_layer_frame_passes_with_its_shares_and_footprint_reported():
    r = _read_matches(_matches(np.random.default_rng(4)), _lattice())
    assert r["tier"] == "tissue_verified", r["reason"]
    assert r["passed_share"] >= kp.PASSED_SHARE_MIN and r["covered_share"] >= kp.COVERED_SHARE_MIN
    assert r["footprint"]["p90_um"] <= r["footprint"]["limit_um"] and not r["scale"]["flag"]


@pytest.mark.parametrize("origin_error", [150.0, 600.0])
def test_a_wrong_reference_origin_is_reported_as_a_footprint_caution_and_sets_no_tier(origin_error):
    rng = np.random.default_rng(4)
    r = _read_matches(_matches(rng, shift=(origin_error / np.sqrt(2),) * 2), _lattice())
    assert r["footprint"]["p90_um"] > r["footprint"]["limit_um"]
    assert any("outline lies" in c for c in r["cautions"]) and "outline" not in (r["reason"] or "")


@pytest.mark.parametrize("factor", [1.1, 1.2])
def test_a_wrong_pixel_size_is_refused_until_it_is_confirmed_and_then_carries_a_footprint_caution(factor):
    m = _matches(np.random.default_rng(4), scale=factor)
    r = _read_matches(m, _lattice())
    assert r["tier"] == "pending" and r["scale"]["refused"] and "pixel size" in r["reason"]
    confirmed = _read_matches(m, _lattice(), pixel_size_confirmed=True)
    assert not confirmed["scale"]["refused"] and any("outline lies" in c for c in confirmed["cautions"])


def test_the_refusal_of_a_wrong_pixel_size_names_the_flag_that_confirms_it():
    r = _read_matches(_matches(np.random.default_rng(4), scale=1.1), _lattice())
    assert r["scale"]["refused"] and "--pixel-size-confirmed" in r["reason"]


def test_a_one_percent_pixel_size_error_is_flagged_not_refused():
    r = _read_matches(_matches(np.random.default_rng(4), scale=1.02), _lattice())
    assert r["scale"]["flag"] and not r["scale"]["refused"]


def test_a_displaced_block_of_the_layer_lowers_the_covered_share_and_is_reported_as_a_caution():
    cut = C[0] + R - 2 * R * 0.2
    m = _matches(np.random.default_rng(4), block=(lambda L: L[:, 0] >= cut, np.array([150.0, 0.0])))
    r = _read_matches(m, _lattice())
    assert r["covered_share"] < kp.COVERED_CAUTION and r["inconclusive_share"] > 0.1
    assert any("checked by matches" in c for c in r["cautions"])


@pytest.mark.parametrize("share", [0.7, 0.8])
def test_a_reference_that_is_a_crop_of_the_layer_is_partial_and_carries_a_caution(share):
    cut = C[0] - R + 2 * R * share
    m = _matches(np.random.default_rng(4), keep=lambda L: L[:, 0] < cut)
    r = _read_matches(m, _lattice())
    assert r["covered_share"] < kp.COVERED_CAUTION and r["passed_share"] >= kp.PASSED_SHARE_MIN
    assert r["covered_share"] == pytest.approx(share, abs=0.1) and any("checked by matches" in c for c in r["cautions"])
    states = {w["state"] for w in r["window_map"]}
    assert "inconclusive" in states and "measured" in states


def test_the_implied_frame_names_scale_anisotropy_and_turn():
    f = kp.implied_frame({"matrix": affine(1.03 * rot(92), (5.0, 5.0)).tolist()})
    assert f["scale"] == pytest.approx(1.03, abs=1e-4) and f["anisotropy"] == pytest.approx(1.0, abs=1e-4)
    assert f["turn_deg"] == pytest.approx(2.0, abs=0.01)
    stretched = kp.scale_verdict(kp.implied_frame({"matrix": affine(np.diag([1.0, 1.08]), (0.0, 0.0)).tolist()}))
    assert stretched["refused"] and stretched["flag"]


def test_a_candidate_with_a_far_lower_error_replaces_a_start_when_its_covered_share_differs_by_noise(monkeypatch):
    monkeypatch.setattr(kp, "improvement", lambda s, c, seed=0, rivals=1: {"lower_um": 14.0, "share_better": 1.0, "infinite": False})
    start = {"tier": "pending", "covered_share": 0.9537, "passed_share": 1.0}
    assert kp.beats(start, {"tier": "pending", "covered_share": 0.9427, "passed_share": 1.0})[0]
    assert not kp.beats(start, {"tier": "pending", "covered_share": 0.80, "passed_share": 1.0})[0]
    assert not kp.beats(start, {"tier": "pending", "covered_share": 0.95, "passed_share": 0.8})[0]


def test_candidates_are_ranked_by_measured_error_not_by_a_tier_that_hangs_on_a_hair_of_coverage(monkeypatch):
    from types import SimpleNamespace

    reads = {"footprint": {"measured": True, "tier": "tissue_verified", "unseen_p90_um": 18.8, "covered_share": 0.8634,
                           "passed_share": 1.0},
             "features": {"measured": True, "tier": "pending", "unseen_p90_um": 0.9, "covered_share": 0.8564, "passed_share": 1.0},
             "mirror": {"measured": True, "tier": "pending", "unseen_p90_um": 0.4, "covered_share": 0.2, "passed_share": 1.0}}
    monkeypatch.setattr(proposers, "_read", lambda t, rec, ev, cons, part=None: reads[rec["name"]])
    items = [SimpleNamespace(name=n, transform={"name": n}) for n in reads]
    _, ranked = proposers._judge(None, items, None, None)
    assert [c.name for c, _ in ranked][:2] == ["features", "footprint"]


def test_a_reason_never_prints_a_share_equal_to_the_need_it_fails():
    from tissuetie.offsets import shown

    assert shown(0.8564, 0.86) == ("0.856", "0.860")
    assert shown(0.80, 0.86) == ("0.80", "0.86")
    assert shown(0.69, 0.86)[0] != shown(0.69, 0.86)[1]


def test_the_pending_reason_of_a_window_measurement_prints_numbers_that_differ():
    from tissuetie.align import pending_reason

    reason = pending_reason({"n_measurable": 10, "covered_share": 0.8564, "n_measured": 9, "passed_share_tissue_level": 1.0},
                            Settings(window_covered_share_min=0.86))
    assert "0.856" in reason and "needs 0.860" in reason


TIERS = ("nucleus_verified", "tissue_verified")
NOT_VERIFIED = ("This tier verifies the registration of the H&E image to the layer's own image, not where the layer's "
                "points sit in that image.")


def record_holds_together(doc: dict) -> None:
    codes = {r["code"] for r in doc["reasons"]}
    if doc["tier"] in TIERS:
        assert "pending" not in codes and "proposed_unverified" not in codes and not doc.get("reason"), doc
    else:
        assert doc["tier"] == "pending" and "pending" in codes and doc.get("reason"), doc


def test_the_spot_tier_says_it_verifies_the_image_to_image_registration_and_not_where_the_points_sit(slide):
    true = CASES["offset"]
    ref, origin = render_reference(slide, true)
    out = proposers.run(_task(slide, true, ref, origin))
    assert out["result"]["tier"] == "tissue_verified"
    assert out["result"]["measurement"]["not_verified"] == NOT_VERIFIED
    doc = transform_document("S", "layer", "spots", out, Settings())
    assert doc["status"] == "verified"
    record_holds_together(doc)


def test_a_footprint_caution_that_fires_sends_a_tiered_section_to_review_with_its_value(slide):
    true = CASES["offset"]
    ref, origin = render_reference(slide, true)
    out = proposers.run(_task(slide, true, ref, (origin[0] + 100.0, origin[1])))
    m = out["result"]["measurement"]
    assert out["result"]["tier"] == "tissue_verified" and m["cautions"]
    assert "caution" in out["needs_review"]
    doc = transform_document("S", "layer", "spots", out, Settings())
    caution = next(r for r in doc["reasons"] if r["code"] == "caution")
    assert doc["status"] == "needs_review" and all(c in caution["text"] for c in m["cautions"])
    assert "um outside the area the matches cover" in caution["text"] and any(ch.isdigit() for ch in caution["text"])
    record_holds_together(doc)


@pytest.mark.parametrize("source", ["supplied", "fit"])
def test_a_layer_with_no_image_of_its_own_gets_no_tier_and_is_pending_with_a_reason(slide, source):
    xy = spot_layer(slide, CASES["offset"])
    t = proposers.Task(slide["pyr"], slide["mask"], xy, None, {"matrix": np.eye(3).tolist()}, source, "same_section",
                       "spots", Settings())
    out = proposers.run(t)
    assert out["result"]["tier"] == "pending" and out["keypoints"] is None
    doc = transform_document("S", "layer", "spots", out, Settings())
    assert doc["status"] == "needs_review" and doc["tier"] == "pending"
    record_holds_together(doc)


def _outcome(tier, needs_review, reason=None, unverified=False):
    return {"first": {}, "result": {"tier": tier, "residual_p90_um": 1.2, "reason": reason,
                                    "measurement": {"reason": reason}}, "transform": {"matrix": np.eye(3).tolist()},
            "kept": True, "source": "fit", "search": None, "proposer": "nucleus_density", "reference_image": None,
            "keypoints": None, "cross_checks": [], "needs_review": needs_review, "candidates": [], "evidence": {},
            "notes": [], "proposed_unverified": unverified}


@pytest.mark.parametrize("tier,needs_review,reason", [
    ("tissue_verified", ["pending", "proposed_unverified"], "no candidate reached a tier; the best one is proposed"),
    ("nucleus_verified", ["proposed_unverified"], "no candidate reached a tier"),
    ("pending", [], None),
    ("pending", ["proposed_unverified"], ""),
    ("tissue_verified", [], "left over from the search"),
])
def test_a_record_holds_a_tier_or_a_pending_reason_never_both_and_never_neither(tier, needs_review, reason):
    doc = transform_document("S", "layer", "cells", _outcome(tier, needs_review, reason, True), Settings())
    record_holds_together(doc)


def _keypoint_file(tmp_path, true, points_um, fixed_um=1.0):
    from tissuetie.transforms import apply_transform

    image_um = apply_transform({"matrix": true.tolist()}, points_um)
    import pandas as pd

    frame = pd.DataFrame({"fixedX": points_um[:, 0] / fixed_um, "fixedY": points_um[:, 1] / fixed_um,
                          "alignmentX": image_um[:, 0] / UM, "alignmentY": image_um[:, 1] / UM})
    path = tmp_path / "keypoints.csv"
    frame.to_csv(path, index=False)
    return path


def test_a_supplied_frame_from_keypoints_is_the_start_that_no_unverified_guess_replaces(slide, tmp_path):
    from tissuetie.propose.supplied import Files

    true = CASES["flip"]
    xy = spot_layer(slide, true)
    xy = xy + np.random.default_rng(3).normal(0, 60.0, xy.shape)
    pick = xy[np.random.default_rng(4).choice(len(xy), 8, replace=False)]
    files = Files(keypoints=_keypoint_file(tmp_path, true, pick), reference_um_per_px=1.0)
    out = entry.align(xy, None, slide["path"], he_um_per_px=UM, pairing="same_section", supplied_files=files, elastic=False)
    assert out["source"] == "supplied"
    assert _error_um(out["result"] if "transform" in out["result"] else out, true, xy) < 1.0, out["notes"]


def test_orientations_that_differ_only_by_a_turn_are_one_hypothesis_when_the_ambiguity_is_counted(slide):
    true = CASES["offset"]
    ref, origin = render_reference(slide, true)
    m = feat.match(Reference(ref, 2.0, "brightfield", origin, "synthetic"), slide["pyr"])
    assert m is not None
    assert m.ambiguity["tied"] == 1 and m.ambiguity["ratio_second_to_best"] < 0.5, m.ambiguity


@pytest.mark.parametrize("case,ref_um", [("offset", 3.0), ("flip", 2.0)])
def test_a_reference_of_unknown_pixel_size_gets_its_size_from_the_match(slide, case, ref_um):
    true = CASES[case]
    ref, origin = render_reference(slide, true, ref_um=ref_um)
    m = feat.match(Reference(ref, 1.0, "brightfield", origin, "synthetic", size_estimated=True), slide["pyr"])
    assert m is not None and m.reference_um_per_px is not None
    assert abs(m.reference_um_per_px / ref_um - 1) < 0.03, m.reference_um_per_px
    cands = feat.fit_candidates(m)
    xy = spot_layer(slide, true)
    assert min(_error_um({"transform": c.transform}, true, xy) for c in cands) < 3.0


def test_an_undeclared_reference_pixel_size_no_longer_drops_the_reference_image(slide, tmp_path):
    from PIL import Image

    from tissuetie.propose.supplied import Files

    true = CASES["flip"]
    ref, origin = render_reference(slide, true, ref_um=3.0)
    Image.fromarray(ref).save(tmp_path / "hires.png")
    xy = spot_layer(slide, true)
    out = entry.align(xy, None, slide["path"], he_um_per_px=UM, pairing="same_section",
                      supplied_files=Files(reference_image=tmp_path / "hires.png"), elastic=False)
    assert out["evidence"].get("image_features", {}).get("reference_um_per_px_from_match"), out["notes"]


@pytest.mark.parametrize("part", ["report", "unseen"])
def test_the_keypoint_route_lists_every_set_in_its_window_map_and_its_numbers_do_not_change(part):
    from tissuetie.propose.nucleus_density import PARTS

    r = _read_matches(_matches(np.random.default_rng(4)), _lattice(), part=PARTS[part])
    wm = r["window_map"]
    assert {w["set"] for w in wm} == {"fit", "select", "report"}
    assert all(w["report"] == (w["set"] == "report") for w in wm)
    assert len({(w["x"], w["y"]) for w in wm}) == len(wm)
    scored = {"report": {"report"}, "unseen": {"select", "report"}}[part]
    assert sum(w["state"] == "measured" and w["set"] in scored for w in wm) == r["n_windows"]
    assert r["tier"] == "tissue_verified"


def _cell_task(slide, true, start, settings):
    from tissuetie.transforms import apply_transform

    rng = np.random.default_rng(2)
    inv = np.linalg.inv(true)
    nuclei = apply_transform({"matrix": inv.tolist()}, slide["cells"])
    xy = nuclei + rng.normal(0, 2.0, nuclei.shape)
    ref, origin = render_reference(slide, true)
    reference = Reference(ref, 2.0, "brightfield", origin, "synthetic")
    task = proposers.Task(slide["pyr"], slide["mask"], xy, nuclei, {"matrix": start.tolist()}, "supplied", "same_section",
                          "cells", settings, reference=reference)
    return task, xy


@pytest.mark.parametrize("offset", [(300.0, 0.0), (0.0, 1000.0)])
def test_a_supplied_frame_the_image_keypoints_contradict_is_set_aside_with_its_numbers(slide, offset):
    true = affine(np.eye(2), (40.0, -25.0))
    start = affine(np.eye(2), offset) @ true
    task, xy = _cell_task(slide, true, start, Settings(window_covered_share_min=1.01))
    out = proposers.run(task)
    assert _error_um(out, true, xy) < 3.0, out["notes"]
    set_aside = out["search"].get("supplied_set_aside")
    assert set_aside is not None
    said = out["result"]["measurement"]["reason"]
    assert "supplied frame was set aside" in said.lower() and "um" in said


def test_a_supplied_frame_within_the_tissue_limit_is_kept_by_the_cross_check(slide):
    true = affine(np.eye(2), (40.0, -25.0))
    start = affine(np.eye(2), (6.0, 0.0)) @ true
    task, xy = _cell_task(slide, true, start, Settings(window_covered_share_min=1.01))
    out = proposers.run(task)
    assert "contradicted" not in str(out["search"].get("supplied_set_aside", ""))
    assert _error_um(out, true, xy) < 8.0


@pytest.mark.parametrize("case", ["offset", "flip", "rot90"])
def test_a_reference_four_times_coarser_than_the_image_is_placed_within_a_fifth_of_a_micrometre(slide, case):
    true = CASES[case]
    ref, origin = render_reference(slide, true, ref_um=2.0)
    t = _task(slide, true, ref, origin, ref_um=2.0, elastic=False)
    out = proposers.run(t)
    assert out["kept"] and out["proposer"] == "image_features"
    assert _error_um(out, true, t.layer_xy) < 0.2


@pytest.mark.parametrize("fraction", [0.0, 0.3])
def test_a_reference_whose_size_does_not_divide_the_work_size_keeps_the_pixel_centre_convention(slide, fraction):
    true = CASES["offset"]
    ref_um = 2.0 + fraction * 0.07
    ref, origin = render_reference(slide, true, ref_um=ref_um)
    t = _task(slide, true, ref, origin, ref_um=ref_um, elastic=False)
    out = proposers.run(t)
    assert out["kept"] and _error_um(out, true, t.layer_xy) < 0.4


def _blobs(width, height, centres, sigma):
    y, x = np.mgrid[0:height, 0:width]
    img = np.zeros((height, width))
    for cx, cy in centres:
        img += np.exp(-((x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2) / (2 * sigma ** 2))
    return np.clip(img * 255, 0, 255).astype(np.uint8)


def _centroid(image, around, radius):
    x0, y0 = int(max(around[0] - radius, 0)), int(max(around[1] - radius, 0))
    patch = image[y0:int(around[1] + radius) + 1, x0:int(around[0] + radius) + 1].astype(float)
    ys, xs = np.mgrid[0:patch.shape[0], 0:patch.shape[1]]
    return np.array([((xs + x0) * patch).sum() / patch.sum(), ((ys + y0) * patch).sum() / patch.sum()])


def _scattered(rng, width, height, margin, apart=45.0):
    pts = [np.array([width - margin, height - margin], float)]
    while len(pts) < 30:
        p = rng.uniform((margin, margin), (width - margin, height - margin))
        if min(np.hypot(*(p - q)) for q in pts) > apart:
            pts.append(p)
    return np.array(pts)


@pytest.mark.parametrize("name", list(feat.DIHEDRAL))
def test_blobs_found_in_a_turned_and_resized_reference_map_back_to_their_centres_by_the_exact_factor_only(name):
    width, height = 1237, 911
    factor = (742 + 0.49) / width
    rng = np.random.default_rng(1)
    centres = _scattered(rng, width, height, 40)
    img = _blobs(width, height, centres, 3.0)
    small = feat._resized(img, factor)
    assert small.shape[1] == 742 and abs(width * factor - 742.49) < 1e-9
    oriented, a = feat._orient(small, name)
    exact = np.array([small.shape[1] / width, small.shape[0] / height])
    nominal = np.array([factor, factor])
    back = np.linalg.inv(np.vstack([a, [0, 0, 1]]))
    errors = {"exact": [], "nominal": []}
    for centre in centres:
        small_xy = centre * exact
        turned = (np.r_[small_xy - 0.5, 1.0] @ np.vstack([a, [0, 0, 1]]).T)[:2]
        found = _centroid(oriented, turned, 6)
        for rule, shown in (("exact", exact), ("nominal", nominal)):
            errors[rule].append(np.hypot(*(feat._reference_edge_px(found[None], a, shown)[0] - centre)))
    assert max(errors["exact"]) * factor < 0.06, max(errors["exact"]) * factor
    assert max(errors["nominal"]) * factor > 0.3, max(errors["nominal"]) * factor


def test_blobs_found_in_the_he_view_map_back_to_their_micrometre_centres_by_the_per_axis_size_only(tmp_path):
    import tifffile

    from tissuetie.pyramid import build_pyramid, open_pyramid

    width, height, um = 1237, 911, 0.5
    rng = np.random.default_rng(2)
    centres = _scattered(rng, width, height, 60)
    img = _blobs(width, height, centres, 6.0)
    rgb = np.repeat((255 - img)[..., None], 3, axis=2)
    tifffile.imwrite(tmp_path / "he.tif", rgb, photometric="rgb", resolution=(1e4 / um, 1e4 / um), resolutionunit="CENTIMETER")
    build_pyramid(tmp_path / "he.tif", tmp_path / "he.ome.tiff", um_per_px_declared=um)
    pyr = open_pyramid(tmp_path / "he.ome.tiff")
    try:
        w_um, h_um = width * um, height * um
        work = w_um / (300 + 0.49)
        view, (x0, y0, sx, sy) = feat._he_view(pyr, (0.0, 0.0, w_um, h_um), work)
        assert view.shape[1] == 300
        dark = (255 - view[..., 0]).astype(np.uint8)
        errors = {"exact": [], "nominal": []}
        for centre in centres * um:
            around = centre / np.array([sx, sy])
            found = _centroid(dark, around, 4)
            exact = np.array([x0, y0]) + (found + 0.5) * np.array([sx, sy])
            nominal = np.array([x0, y0]) + (found + 0.5) * work
            errors["exact"].append(np.hypot(*(exact - centre)) / work)
            errors["nominal"].append(np.hypot(*(nominal - centre)) / work)
        assert max(errors["exact"]) < 0.12, max(errors["exact"])
        assert max(errors["nominal"]) > 0.3, max(errors["nominal"])
    finally:
        pyr.close()


def _square(cx, cy, half=5.0, closed=False):
    ring = [(cx - half, cy - half), (cx + half, cy - half), (cx + half, cy + half), (cx - half, cy + half)]
    return ring + ([ring[0]] if closed else [])


def test_a_multinucleate_cell_gives_one_centroid_per_nucleus_and_a_closing_vertex_changes_nothing():
    import pandas as pd

    from tissuetie.propose import nucleus_layer

    for closed in (False, True):
        rows = [("c1", 1, x, y) for x, y in _square(10, 10, closed=closed)] + [("c1", 2, x, y) for x, y in _square(90, 10, closed=closed)]
        frame = pd.DataFrame(rows, columns=["cell_id", "label_id", "vertex_x", "vertex_y"])
        assert np.allclose(nucleus_layer.centroids(frame), [[10, 10], [90, 10]])
    open_ring = pd.DataFrame([("a", x, y) for x, y in _square(3, 4)], columns=["cell_id", "vertex_x", "vertex_y"])
    skewed = pd.DataFrame([("a", 0, 0), ("a", 0, 0), ("a", 0, 0), ("a", 9, 0), ("a", 9, 3)], columns=["cell_id", "vertex_x", "vertex_y"])
    assert np.allclose(nucleus_layer.centroids(open_ring), [[3, 4]]) and np.allclose(nucleus_layer.centroids(skewed), [[6.0, 1.0]])


def test_the_centroid_is_the_area_weighted_one_and_a_degenerate_ring_falls_back_to_the_vertex_mean():
    import pandas as pd

    from tissuetie.propose import nucleus_layer

    triangle = [("t", 0, 0), ("t", 6, 0), ("t", 0, 3), ("t", 0, 3), ("t", 0, 3)]
    line = [("l", 0, 0), ("l", 4, 0), ("l", 8, 0)]
    got = nucleus_layer.centroids(pd.DataFrame(triangle + line, columns=["cell_id", "vertex_x", "vertex_y"]))
    assert np.allclose(got, [[4.0, 0.0], [2.0, 1.0]])


def test_the_haematoxylin_channel_is_the_same_whole_or_in_bands():
    from tissuetie.stain import hed

    rng = np.random.default_rng(8)
    rgb = rng.integers(0, 256, (700, 900, 3), dtype=np.uint8)
    rgb[:30] = 0
    whole = feat.haematoxylin(rgb)
    h = hed(rgb)[..., 0]
    valid = rgb.max(axis=-1) > feat.PADDING
    top = float(np.percentile(h[valid], 99.5))
    expected = (np.clip(np.where(valid, h, 0.0) / max(top, 1e-6), 0, 1) * 255).astype(np.uint8)
    assert np.array_equal(whole, expected)


def test_a_refused_pixel_size_sends_the_section_to_review_under_its_own_code(slide):
    true = CASES["offset"]
    ref, origin = render_reference(slide, true)
    out = proposers.run(_task(slide, true, ref, origin, ref_um=2.2))
    assert out["result"]["tier"] == "pending" and out["result"]["measurement"]["implied_frame"]["refused"]
    assert "scale_conflict" in out["needs_review"] and "footprint_conflict" not in out["needs_review"]


def test_a_layer_off_the_tissue_sends_the_section_to_review_under_the_footprint_code(slide, monkeypatch):
    true = CASES["offset"]
    ref, origin = render_reference(slide, true)
    real = proposers.layer_on_tissue
    monkeypatch.setattr(proposers, "layer_on_tissue", lambda *a, **k: {**real(*a, **k), "measured": True, "ok": False,
                                                                         "share_on_tissue": 0.2})
    out = proposers.run(_task(slide, true, ref, origin))
    assert out["result"]["tier"] == "pending" and "footprint disagrees" in out["result"]["measurement"]["reason"]
    assert "footprint_conflict" in out["needs_review"] and "scale_conflict" not in out["needs_review"]


def test_a_section_that_passes_both_checks_carries_neither_conflict_code(slide):
    true = CASES["offset"]
    ref, origin = render_reference(slide, true)
    out = proposers.run(_task(slide, true, ref, origin))
    assert out["result"]["tier"] == "tissue_verified"
    assert not {"scale_conflict", "footprint_conflict"} & set(out["needs_review"])


@pytest.mark.parametrize("name", list(feat.DIHEDRAL))
def test_an_oriented_image_keeps_every_pixel_column_and_row(name):
    img = np.arange(1, 13, dtype=np.uint8).reshape(3, 4) * 10
    oriented, a = feat._orient(img, name)
    assert sorted(oriented.ravel().tolist()) == sorted(img.ravel().tolist())


def test_a_mirrored_row_keeps_its_edge_pixel():
    img = np.array([[10, 20, 30]], np.uint8)
    oriented, _ = feat._orient(img, "flip_x")
    assert oriented.tolist() == [[30, 20, 10]]
