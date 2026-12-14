import numpy as np

from tissuetie import align, offsets
from tissuetie.tissue import TissueMask, TissueSettings


def _section(n_windows, blocks, pools=None):
    pools = pools or list(range(n_windows))
    xy = np.array([(i * 160.0, 0.0) for i in range(n_windows)])
    units = []
    for p in sorted(set(pools)):
        members = [i for i, q in enumerate(pools) if q == p]
        units.append({"state": offsets.MEASURED, "offset": (1.0, 0.0), "err": 1.0, "n_points": 50 * len(members),
                      "n_nuclei": 60 * len(members), "matched": 40 * len(members), "distances": np.ones(5),
                      "windows": [tuple(xy[i]) for i in members]})
    return {"x": xy[:, 0], "y": xy[:, 1], "state": np.full(n_windows, offsets.MEASURED), "err": np.ones(n_windows),
            "offset": np.tile([1.0, 0.0], (n_windows, 1)), "unit_of": np.array(pools), "reason": [""] * n_windows,
            "resolved": np.zeros(n_windows, bool), "method": [align.FIRST_READ] * n_windows,
            "n_points": np.full(n_windows, 50), "block": np.array(blocks), "units": units}


def test_one_pooled_offset_in_one_block_is_not_a_measured_section():
    pooled = align.section_block(_section(3, [0, 0, 0], pools=[0, 0, 0]), True, settle=True)
    assert pooled["measured"] is False and pooled["n_measured"] == 3 and pooled["n_measured_pools"] == 1
    assert "independent offsets" in pooled["reason"]
    alone = align.section_block(_section(3, [0, 0, 0]), True, settle=True)
    assert alone["measured"] is False and alone["n_measured_blocks"] == 1
    spread = align.section_block(_section(6, [0, 0, 0, 1, 1, 1]), True, settle=True)
    assert spread["measured"] is True and spread["n_measured_pools"] == 6 and spread["n_measured_blocks"] == 2


def test_the_evidence_route_is_the_measured_one_for_the_kind_and_the_block():
    nucleus = {"measured": False, "covered_share": 0.4}
    cells = {"measured": True, "covered_share": 0.95}
    r = {"tier": "tissue_verified", "nucleus": nucleus, "cells": cells,
         "records": {"nucleus": {"x": np.zeros(1)}, "cells": {"x": np.zeros(1)}}}
    assert align._kind(r) == "cells" and align._block(r) is cells
    both = {**r, "nucleus": {"measured": True, "covered_share": 0.9}}
    assert align._kind(both) == "nucleus" and align._block(both) is both["nucleus"]
    neither = {**r, "cells": {"measured": False}}
    assert align._kind(neither) == "nucleus" and align._block(neither) is nucleus


def _slide():
    return TissueMask(np.ones((1000, 1000), bool), 1.0, 0.0, TissueSettings())


def _layer(rng, boxes, per_window=25):
    pts = []
    for x0, y0, x1, y1 in boxes:
        n = int(per_window * (x1 - x0) * (y1 - y0) / 160.0 ** 2)
        pts.append(np.c_[rng.uniform(x0, x1, n), rng.uniform(y0, y1, n)])
    return np.vstack(pts)


def _states(points, state):
    cells = np.unique(np.floor(points / 160.0).astype(int), axis=0)
    cells = cells[(cells[:, 0] >= 0) & (cells[:, 0] < 6) & (cells[:, 1] >= 0) & (cells[:, 1] < 6)]
    return {"x": cells[:, 0] * 160.0, "y": cells[:, 1] * 160.0, "state": np.full(len(cells), state)}


def test_a_fragment_moved_off_the_slide_loses_whole_capture_and_a_single_fragment_keeps_it():
    rng = np.random.default_rng(0)
    single = _layer(rng, [(0, 0, 960, 960)])
    one = align.capture_account(single, _slide(), [_states(single, offsets.MEASURED)], 0.75)
    assert one["whole_capture"] and one["n_major_fragments"] == 1
    assert one["support_windows"] == one["tissue_windows"] == 36 and one["measured_of_support"] == 1.0
    half = _layer(rng, [(0, 0, 480, 960)])
    part = align.capture_account(half, _slide(), [_states(half, offsets.MEASURED)], 0.75)
    assert part["whole_capture"] and part["support_windows"] < part["tissue_windows"]
    two = np.vstack([_layer(rng, [(0, 0, 480, 960)]), _layer(rng, [(5000, 5000, 5480, 5960)])])
    moved = align.capture_account(two, _slide(), [_states(two, offsets.MEASURED)], 0.75)
    assert not moved["whole_capture"] and moved["n_major_fragments"] == 2
    assert [f["placed"] for f in sorted(moved["fragments"], key=lambda f: -f["support_windows"])] == [True, False]
    on = np.vstack([_layer(rng, [(0, 0, 320, 960)]), _layer(rng, [(640, 0, 960, 960)])])
    both = align.capture_account(on, _slide(), [_states(on, offsets.MEASURED)], 0.75)
    assert both["whole_capture"] and both["n_major_fragments"] == 2
    unread = align.capture_account(on, _slide(), [_states(on, offsets.INCONCLUSIVE)], 0.75)
    assert not unread["whole_capture"]


def test_a_section_with_a_fragment_off_the_tissue_is_not_measured_and_says_why():
    rng = np.random.default_rng(1)
    two = np.vstack([_layer(rng, [(0, 0, 480, 960)]), _layer(rng, [(5000, 5000, 5480, 5960)])])
    capture = align.capture_account(two, _slide(), [_states(two, offsets.MEASURED)], 0.75)
    block = align.section_block(_section(6, [0, 0, 0, 1, 1, 1]), True, settle=True, capture=capture)
    assert block["measured"] is False and "capture has 2 fragments" in block["reason"]
