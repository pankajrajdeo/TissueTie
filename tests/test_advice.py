import json

from tissuetie import advice, project
from tissuetie.advice import next_steps

LIMITS = {"nucleus_um": 3, "tissue_um": 28, "region_um": 100}
REFERENCE = {"source": "hires.png", "pixel_size_from": "declared", "size_estimated": False}


def record(**over):
    base = {"tier": "pending", "status": "needs_review", "reasons": [{"code": "pending", "text": "x"}], "residual_um": None,
            "unit": "spot", "limits": LIMITS, "project": "proj", "reference_image": REFERENCE, "measurement": {}, "notes": []}
    return {**base, **over}


def said(steps, *words):
    return [s for s in steps if all(w in s for w in words)]


def test_a_verified_section_with_nothing_to_add_has_no_next_step():
    assert next_steps({"tier": "tissue_verified", "status": "verified", "reasons": [], "residual_um": 1.0, "unit": "spot",
                       "reference_image": REFERENCE, "limits": LIMITS}) == []
    assert next_steps({"tier": "nucleus_verified", "status": "verified", "reasons": [], "unit": "cell", "nucleus_positions": True}) == []


def test_a_spot_layer_with_no_image_of_its_own_is_told_to_give_one():
    steps = next_steps(record(reference_image=None, residual_um=106.0,
                              reasons=[{"code": "pending", "text": "x"}, {"code": "proposed_unverified", "text": "y"}]))
    assert steps[0] == ("No image of the layer's own was found. Give --reference IMAGE, or keep tissue_hires_image.png in the "
                        "folder: without it this layer cannot reach a tier.")
    assert "Open the review app (tissuetie serve proj) and look at the proposed placement, or give a starting alignment with --alignment." in steps
    assert not said(steps, "above the")


def test_a_cell_layer_is_not_told_it_needs_an_image_of_its_own():
    assert not said(next_steps(record(unit="cell", reference_image=None, residual_um=80.0)), "No image of the layer's own")


def test_cell_centres_without_nucleus_positions_name_the_file_and_the_columns_the_reader_uses():
    steps = next_steps({"tier": "tissue_verified", "status": "verified", "reasons": [], "unit": "cell", "nucleus_positions": False,
                        "residual_um": 0.2})
    [step] = steps
    for word in ("nucleus_boundaries", "cell_id", "vertex_x", "vertex_y", "--platform xenium", "x_centroid", "nucleus_verified"):
        assert word in step
    assert next_steps({"tier": "nucleus_verified", "status": "verified", "reasons": [], "unit": "cell", "nucleus_positions": False}) == []


def test_a_proposed_unverified_placement_sends_the_person_to_the_review_app():
    steps = next_steps(record(residual_um=60.0, reasons=[{"code": "pending", "text": "x"}, {"code": "proposed_unverified", "text": "y"}]))
    assert steps == ["Open the review app (tissuetie serve proj) and look at the proposed placement, or give a starting alignment with --alignment."]


def test_too_little_readable_tissue_is_not_called_a_wrong_placement():
    block = {"covered_share": 0.4, "needs": {"covered_share": 0.75, "passed_share": 0.9}}
    [step] = next_steps(record(residual_um=None, measurement=block))
    assert "lack of readable tissue" in step and "not because the placement is known to be wrong" in step
    assert "0.40" in step and "0.75" in step
    [step] = next_steps(record(residual_um=None, reasons=[{"code": "not_measured", "text": "x"}]))
    assert "lack of readable tissue" in step


def test_an_error_above_the_limit_is_named_with_its_value():
    [step] = next_steps(record(residual_um=63.5))
    assert "63.5 um" in step and "28 um" in step and "tissuetie serve proj" in step and "lack of readable" not in step


def test_a_low_passed_share_with_a_small_error_says_so():
    block = {"covered_share": 0.9, "needs": {"covered_share": 0.75, "passed_share": 0.9}, "passed_share": {"nucleus_level": 0.5, "tissue_level": 0.8}}
    [step] = next_steps(record(residual_um=0.5, measurement=block))
    assert "passed share is 0.80" in step and "needs 0.90" in step


def test_cross_checks_that_disagree_name_the_source_and_the_gap():
    checks = [{"source": "loupe.json", "kind": "transform", "median_um": 61.2, "limit_um": 28.0, "flag": True}]
    steps = next_steps(record(tier="tissue_verified", reasons=[{"code": "checks_disagree", "text": "x"}], residual_um=1.0, cross_checks=checks))
    [step] = steps
    assert "loupe.json" in step and "61.2" in step and "compare the two" in step
    steps = next_steps({"tier": "tissue_verified", "needs_review": ["cross_check_disagrees"], "measurement": {"cross_check": {"gap_um": 4.5}}})
    assert said(steps, "second read of the nuclei", "4.5 um")
    assert next_steps({"tier": "pending", "needs_review": ["disagreement"], "residual_um": 90.0, "limits": LIMITS,
                       "cross_checks": checks}) and said(next_steps({"needs_review": ["disagreement"], "tier": "pending",
                                                                      "cross_checks": checks}), "supplied alignment")


def test_an_estimated_pixel_size_and_a_scale_that_is_off_are_named():
    estimated = {**REFERENCE, "pixel_size_from": "estimated from the match to the H&E", "size_estimated": True}
    steps = next_steps(record(tier="tissue_verified", status="verified", reasons=[], residual_um=1.0, reference_image=estimated))
    assert said(steps, "estimated from the match", "--reference-um-per-px")
    steps = next_steps(record(tier="tissue_verified", reasons=[], needs_review=["pixel_size"], residual_um=1.0,
                              measurement={"implied_frame": {"scale": 1.07}}))
    assert said(steps, "scale of 1.07", "--um-per-px", "--reference-um-per-px", "--coordinate-um-per-px")
    steps = next_steps(record(tier="tissue_verified", reasons=[], residual_um=1.0, notes=["Pixel size disagreement: a differs from b."]))
    assert said(steps, "Two pixel sizes disagree")


def test_a_review_only_result_with_no_specific_cause_still_gets_one_line():
    [step] = next_steps(record(tier="tissue_verified", reasons=[{"code": "caution", "text": "x"}], residual_um=1.0))
    assert "tissuetie serve proj" in step


def test_the_result_of_check_has_no_review_app_to_open():
    steps = next_steps({"tier": "pending", "residual_um": 90.0, "limits": {"nucleus_um": 3, "tissue_um": 28}, "notes": [],
                        "unit": "cell", "reference_image": None, "nucleus_positions": True})
    [step] = steps
    assert "tissuetie align" in step and "review app" not in step


def test_the_summary_and_the_pair_helper_read_the_stored_files(tmp_path):
    folder = tmp_path / "sections" / "S" / "layer"
    folder.mkdir(parents=True)
    doc = {"section": "S", "layer": "layer", "unit": "spot", "tier": "pending", "residual_um": 90.0, "status": "needs_review",
           "fitted_um": None, "proposer": "footprint", "source": "proposed",
           "reasons": [{"code": "pending", "text": "x"}, {"code": "proposed_unverified", "text": "y"}], "limits": LIMITS}
    (folder / "transform.json").write_text(json.dumps(doc))
    (folder / "measurement.json").write_text(json.dumps({"reference_image": None, "notes": [], "measurement": {}, "needs_review": []}))
    steps = advice.for_pair(tmp_path, "S", "layer")
    assert steps[0].startswith("No image of the layer's own") and len(steps) == 2
    assert advice.for_pair(tmp_path, "S", "missing") == []
    assert " | ".join(steps) == project.summary_table(tmp_path, {"name": "p", "pairs": [
        {"section": "S", "layer": "layer", "platform": "visium", "n_points": 3}]}).iloc[0]["next_steps"]


def test_a_manual_correction_does_not_inherit_the_measurement_of_the_first_run():
    steps = next_steps(advice.merged("proj", {"tier": "pending", "source": "manual", "status": "needs_review", "residual_um": 90.0,
                                              "unit": "spot", "limits": LIMITS, "reasons": [{"code": "pending", "text": "x"}]},
                                     {"reference_image": None, "measurement": {"covered_share": 0.1, "needs": {"covered_share": 0.75}}}))
    assert len(steps) == 1 and steps[0].startswith("The error measured")
