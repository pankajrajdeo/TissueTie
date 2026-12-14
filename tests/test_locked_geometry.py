import copy
import json

import numpy as np
import pytest
import tifffile

from tissuetie import align, keypoints as kp
from tissuetie.align import apply
from tissuetie.propose import run as proposers
from tissuetie.propose.base import Reference
from tissuetie.propose.nucleus_density import REPORT, SELECT
from tissuetie.pyramid import build_pyramid, open_pyramid
from tissuetie.settings import Settings
from tissuetie.tissue import POROUS, find_tissue
from synthetic_histology import _section_image
from synthetic_registration import H, UM as SLIDE_UM, W, affine, make_slide, render_reference, spot_layer

UM = 0.5
SECTION_W, SECTION_H = 2400, 2200


@pytest.fixture(scope="module")
def section(tmp_path_factory):
    root = tmp_path_factory.mktemp("locked")
    rng = np.random.default_rng(5)
    img, _, cells = _section_image(rng, SECTION_W, SECTION_H, UM, (SECTION_W * UM * 0.4, SECTION_H * UM * 0.55, 90.0))
    raw = root / "s.tif"
    tifffile.imwrite(raw, img, photometric="rgb", resolution=(1e4 / UM, 1e4 / UM), resolutionunit="CENTIMETER")
    build_pyramid(raw, root / "s.ome.tiff", um_per_px_declared=UM)
    pyr = open_pyramid(root / "s.ome.tiff")
    yield {"pyr": pyr, "mask": find_tissue(pyr, POROUS), "cells": cells}
    pyr.close()


@pytest.fixture(scope="module")
def slide(tmp_path_factory):
    s = make_slide(tmp_path_factory.mktemp("locked_spots"))
    yield s
    s["pyr"].close()


def _cell_task(section, shift=(45.0, -30.0), **kw):
    rng = np.random.default_rng(1)
    true = np.eye(3)
    true[:2, 2] = shift
    nuclei = apply(np.linalg.inv(true), section["cells"] + rng.normal(0, 0.6, section["cells"].shape))
    xy = nuclei + rng.normal(0, 2.0, nuclei.shape)
    return proposers.Task(section["pyr"], section["mask"], xy, nuclei, {"matrix": np.eye(3).tolist()}, "fit", "same_section",
                          "cells", Settings(), elastic=False, **kw)


def _force_report(monkeypatch, tier):
    real = proposers._measure

    def measure(t, rec, **kw):
        out = real(t, rec, **kw)
        if kw.get("part") == REPORT:
            out = {**out, "tier": tier}
        return out

    monkeypatch.setattr(proposers, "_measure", measure)


def _decisions(out):
    return {"transform": json.dumps(out["transform"], sort_keys=True, default=str), "kept": out["kept"], "proposer": out["proposer"],
            "candidates": json.dumps(out["candidates"], sort_keys=True, default=str),
            "search": json.dumps(out["search"], sort_keys=True, default=str) if out["search"] else None,
            "polish": json.dumps((out["evidence"] or {}).get("polish"), sort_keys=True, default=str),
            "polished": out.get("polished", False)}


@pytest.mark.parametrize("tier", ["nucleus_verified", "pending"])
def test_the_report_windows_do_not_choose_the_cells_route_geometry(section, monkeypatch, tier):
    base = proposers.run(_cell_task(section))
    _force_report(monkeypatch, tier)
    forced = proposers.run(_cell_task(section))
    assert forced["result"]["tier"] == tier
    assert forced["kept"] and base["kept"]
    assert _decisions(forced) == _decisions(base)


def test_a_better_candidate_on_the_select_windows_still_replaces_a_start_that_is_wrong(section):
    task = _cell_task(section)
    out = proposers.run(task)
    got = apply(out["transform"], task.nuclei_xy)
    assert out["kept"] and np.median(np.hypot(*(got - section["cells"]).T)) < 1.5
    assert out["result"]["measurement"]["windows"] is not None


def test_a_start_that_passes_on_the_select_windows_is_not_searched_whatever_the_report_windows_say(section, monkeypatch):
    real = proposers._measure

    def measure(t, rec, **kw):
        out = real(t, rec, **kw)
        if kw.get("part") == SELECT and rec == t.start:
            out = {**out, "tier": "nucleus_verified"}
        return out

    monkeypatch.setattr(proposers, "_measure", measure)
    out = proposers.run(_cell_task(section))
    assert not out["kept"] and out["search"] is None


def _spot_task(slide, true, ref_img, origin):
    xy = spot_layer(slide, true)
    ref = Reference(ref_img, 2.0, "brightfield", origin, "synthetic")
    return proposers.Task(slide["pyr"], slide["mask"], xy, None, {"matrix": np.eye(3).tolist()}, "fit", "same_section", "spots",
                          Settings(), reference=ref)


def test_the_report_windows_do_not_choose_the_spot_route_geometry(slide, monkeypatch):
    true = affine(np.eye(2), (45.0, -30.0))
    ref, origin = render_reference(slide, true)
    base = proposers.run(_spot_task(slide, true, ref, origin))
    real = proposers._read

    def worse(t, record, evidence, cons, part=REPORT):
        out = real(t, record, evidence, cons, part)
        if part == REPORT and out.get("measured"):
            out = {**out, "unseen_p90_um": out["unseen_p90_um"] + 50.0}
        return out

    monkeypatch.setattr(proposers, "_read", worse)
    forced = proposers.run(_spot_task(slide, true, ref, origin))
    assert forced["result"]["measurement"]["registration_error_um"]["p90"] > base["result"]["measurement"]["registration_error_um"]["p90"] + 40
    assert _decisions(forced) == _decisions(base)


def test_the_report_windows_do_not_choose_the_footprint_route_without_a_reference(slide, monkeypatch):
    xy = spot_layer(slide, affine(np.diag([-1.0, 1.0]), (W * SLIDE_UM, 0.0)))
    xy = xy + np.random.default_rng(3).normal(0, 60.0, xy.shape)

    def task():
        return proposers.Task(slide["pyr"], slide["mask"], xy, None, {"matrix": np.eye(3).tolist()}, "fit", "same_section", "spots",
                              Settings())

    base = proposers.run(task())
    _force_report(monkeypatch, "tissue_verified")
    forced = proposers.run(task())
    assert forced["result"]["tier"] == "tissue_verified"
    assert _decisions(forced) == _decisions(base)


def test_report_windows_are_read_once_on_the_locked_record(section, monkeypatch):
    seen = []
    real = proposers._measure

    def measure(t, rec, **kw):
        if kw.get("part") == REPORT:
            seen.append(json.dumps(rec, sort_keys=True, default=str))
        return real(t, rec, **kw)

    monkeypatch.setattr(proposers, "_measure", measure)
    reads = []
    real_align = align.measure

    def counting(*a, **kw):
        if kw.get("part") == REPORT:
            reads.append(1)
        return real_align(*a, **kw)

    monkeypatch.setattr(align, "measure", counting)
    monkeypatch.setattr(proposers, "measure", counting)
    out = proposers.run(_cell_task(section))
    assert out["kept"]
    final = json.dumps(out["transform"], sort_keys=True, default=str)
    assert seen.count(final) == 1
    assert len(reads) == 2


def test_the_null_comparison_count_of_a_keypoint_consensus_is_kept_per_held_out_subset():
    from tissuetie.propose.image_features import Matches
    from tissuetie.propose.nucleus_density import FIT, WINDOW_UM, in_part

    rng = np.random.default_rng(3)
    cells = [(cx, cy) for cx in range(0, 40) for cy in range(0, 40)]
    fit_w = [c for c in cells if in_part(c[0], c[1], FIT)][:6]
    sel_w = [c for c in cells if in_part(c[0], c[1], SELECT)][:5]
    rep_w = [c for c in cells if in_part(c[0], c[1], REPORT)][:5]
    assert len(sel_w) == 5 and len(rep_w) == 5

    def points(windows, per):
        return np.vstack([(np.array(w) + rng.uniform(0.05, 0.95, (per, 2))) * WINDOW_UM for w in windows])

    fit, sel, rep = points(fit_w, 6), points(sel_w, 8), points(rep_w, 8)
    image = np.vstack([fit, sel, rep])
    matches = Matches(layer_um=image + rng.normal(0, 0.2, image.shape), image_um=image, orientation="identity", scale=1.0,
                      polarity="same", work_um=2.0)
    fit_mask = np.r_[np.ones(len(fit), bool), np.zeros(len(sel) + len(rep), bool)]
    cons = kp.Consensus(fit_mask, ~fit_mask, 6.0, int(fit_mask.sum()), int((~fit_mask).sum()), 20.0, {SELECT: 32.0, REPORT: 8.0})
    identity = {"matrix": np.eye(3).tolist()}
    assert not kp.read(identity, matches, cons, limit_um=5.0, part=SELECT)["measured"]
    assert kp.read(identity, matches, cons, limit_um=5.0, part=REPORT)["measured"]
