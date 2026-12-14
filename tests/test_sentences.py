import numpy as np
import pytest

import test_alignment_proposers as P
from tissuetie import align, keypoints as kp
from tissuetie.project import REASON_TEXT, transform_document
from tissuetie.propose import run as proposers
from tissuetie.settings import Settings
from synthetic_registration import render_reference, spot_layer


def is_sentence(text) -> bool:
    return isinstance(text, str) and bool(text) and text[0].isupper() and text.endswith(".") and not text.endswith("..") \
        and ".;" not in text


def test_every_stored_reason_text_is_a_sentence():
    assert all(is_sentence(t) for t in REASON_TEXT.values()), REASON_TEXT


def test_the_pending_reason_of_a_window_measurement_is_a_sentence():
    m = {"n_measurable": 40, "covered_share": 0.4, "largest_unread_share": 0.3, "n_measured": 16,
         "passed_share_tissue_level": 0.8}
    reason = align.pending_reason(m, Settings())
    assert is_sentence(reason) and reason.count("; ") == 2, reason
    assert is_sentence(align.pending_reason({"n_measurable": 0}, Settings()))


def test_the_reasons_and_cautions_of_the_keypoint_route_are_sentences():
    r = P._read_matches(P._matches(np.random.default_rng(4), keep=lambda L: L[:, 0] < P.C[0] - P.R + 2 * P.R * 0.3,
                                   shift=(150.0, 150.0)), P._lattice())
    assert r["reason"] and is_sentence(r["reason"]), r["reason"]
    assert r["cautions"] and all(is_sentence(c) for c in r["cautions"]), r["cautions"]
    scaled = P._read_matches(P._matches(np.random.default_rng(4), scale=1.2), P._lattice())
    assert is_sentence(scaled["reason"]), scaled["reason"]


def test_the_sentences_a_spot_record_shows_are_sentences(tmp_path_factory):
    slide = P.make_slide(tmp_path_factory.mktemp("sentences"))
    try:
        true = P.CASES["offset"]
        ref, origin = render_reference(slide, true)
        out = proposers.run(P._task(slide, true, ref, (origin[0] + 150.0, origin[1])))
        m = out["result"]["measurement"]
        assert is_sentence(m["verified"]) and is_sentence(m["not_verified"])
        assert m["cautions"] and all(is_sentence(c) for c in m["cautions"])
        assert is_sentence(m["reason"]), m["reason"]
        doc = transform_document("S", "layer", "spots", out, Settings())
        assert is_sentence(doc["reason"]) and all(is_sentence(r["text"]) for r in doc["reasons"]), doc["reasons"]
        bare = proposers.run(proposers.Task(slide["pyr"], slide["mask"], spot_layer(slide, true), None,
                                            {"matrix": np.eye(3).tolist()}, "fit", "same_section", "spots", Settings()))
        doc = transform_document("S", "layer", "spots", bare, Settings())
        assert is_sentence(doc["reason"]) and all(is_sentence(r["text"]) for r in doc["reasons"]), doc
    finally:
        slide["pyr"].close()


def test_the_reasons_of_a_window_measurement_and_its_windows_are_sentences(section_slide):
    xy = np.random.default_rng(9).uniform([0, 0], [500, 450], (len(section_slide["cells"]), 2))
    r = align.measure(section_slide["pyr"], xy, xy, section_slide["mask"], pairing="same_section", unit="cells",
                      settings=Settings())
    assert is_sentence(r["measurement"]["reason"]), r["measurement"]["reason"]
    reasons = {w["reason"] for w in r["measurement"]["window_map"] if w["reason"]}
    assert reasons and all(is_sentence(x) for x in reasons), reasons
    assert is_sentence(r["measurement"]["verified"]) and is_sentence(r["measurement"]["not_verified"])


@pytest.fixture(scope="module")
def section_slide(tmp_path_factory):
    slide = P.make_slide(tmp_path_factory.mktemp("sentences_window"))
    yield slide
    slide["pyr"].close()


def test_a_pending_measurement_that_read_nothing_still_carries_its_reason(section_slide):
    xy = np.random.default_rng(9).uniform([0, 0], [500, 450], (400, 2))
    r = align.measure(None, xy, None, section_slide["mask"], pairing="same_section", unit="spots", settings=Settings())
    assert r["tier"] == "pending"
    assert is_sentence(r["measurement"]["reason"]) and is_sentence(r["measurement"]["verified"]), r["measurement"]
