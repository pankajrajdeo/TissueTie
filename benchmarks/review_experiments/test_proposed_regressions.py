"""Regression tests proposed by the back-end review. Each asserts the behaviour the fix should give, so each FAILS on the
present code. They live here because tests/ is not to be edited during the review; copy them to tests/ with the fixes.
Run: PYTHONPATH=benchmarks/review_experiments python -m pytest -q -p no:cacheprovider benchmarks/review_experiments/test_proposed_regressions.py"""
import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from common import MARGIN, WIN, decide, nucleus_tier, points, record, window_pair
from tissuetie import export
from tissuetie.propose import readers


def test_partial_alignment_is_not_nucleus_verified():
    rng = np.random.default_rng(1)
    recs = []
    for k in range(300):
        shift = np.array([40.0, 0.0]) if k % 10 < 7 else np.zeros(2)
        he, pts, *_ = window_pair(rng, 2e-3, 0.2, 0.2, 0.7, 0.7, shift)
        recs.append(record(he, pts))
    assert nucleus_tier(decide(recs)) != "nucleus"


def test_a_lattice_shifted_by_one_period_is_not_nucleus_verified():
    rng = np.random.default_rng(2)
    a = 8.0
    recs = []
    for _ in range(16):
        g = np.arange(-MARGIN - 3 * a, WIN + MARGIN + 3 * a, a)
        gx, gy = np.meshgrid(g, g)
        t = np.c_[gx.ravel(), gy.ravel()] + rng.normal(0, 0.5, (gx.size, 2))
        t = t[(t >= -MARGIN).all(axis=1) & (t < WIN + MARGIN).all(axis=1)]
        he, pts, *_ = window_pair(rng, 0, 0.2, 0.2, 0.7, 0.7, np.array([a, 0.0]), truth=t)
        recs.append(record(he, pts))
    assert nucleus_tier(decide(recs)) != "nucleus"


def test_visium_hd_bin_pitch_is_not_taken_as_100_um():
    um_px = 0.35
    rows = [(f"b{r}_{c}", 1, r, c, 1000 + r * 2.0 / um_px, 1000 + c * 2.0 / um_px) for r in range(40) for c in range(60)]
    pos = pd.DataFrame(rows, columns=readers.POSITION_COLUMNS)
    assert readers.lattice_um_per_px(pos) == pytest.approx(um_px, rel=0.01)


def test_explorer_matrix_written_maps_he_pixels_to_fixed_pixels():
    th = np.deg2rad(2.0)
    M = np.eye(3)
    M[:2, :2] = [[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]]
    M[:2, 2] = [1500.0, -900.0]
    fixed_um, he_um = 0.2125, 0.25
    P = export.explorer_matrix({"matrix": M.tolist()}, he_um, fixed_um)
    layer_um = np.array([[1000.0, 1000.0], [5000.0, 2000.0]])
    he_um_pts = layer_um @ M[:2, :2].T + M[:2, 2]
    he_px = he_um_pts / he_um
    fixed_px = layer_um / fixed_um
    got = (P @ np.c_[he_px, np.ones(2)].T).T[:, :2]
    assert np.allclose(got, fixed_px, atol=1e-6)


def test_sixteen_bit_images_are_scaled_not_saturated():
    from tissuetie.pyramid import _rgb
    a = (np.random.default_rng(0).random((64, 64, 3)) * 60000).astype(np.uint16)
    assert (_rgb(a) == 255).mean() < 0.05


def test_non_square_pixels_are_refused_or_handled():
    import tifffile
    from tissuetie.pyramid import Pyramid
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "ns.ome.tiff"
        tifffile.imwrite(p, np.zeros((300, 400, 3), np.uint8), photometric="rgb", ome=True,
                         metadata={"axes": "YXS", "PhysicalSizeX": 0.25, "PhysicalSizeXUnit": "µm", "PhysicalSizeY": 0.5,
                                   "PhysicalSizeYUnit": "µm"})
        with pytest.raises(ValueError):
            Pyramid(p).close()


def test_nucleus_centroids_are_in_pixel_edge_coordinates():
    from tissuetie.propose.nucleus_density import _he_nuclei
    from tissuetie.pyramid import PlainImage
    img = np.full((600, 600, 3), 235, np.uint8)
    yy, xx = np.mgrid[0:600, 0:600]
    img[(xx - 120) ** 2 + (yy - 100) ** 2 <= 36] = (90, 50, 140)
    pyr = PlainImage(img, 0.5)
    got = _he_nuclei(pyr, 0.0, 0.0, 0.0)
    assert len(got) == 1
    assert np.allclose(got[0], [(120 + 0.5) * 0.5, (100 + 0.5) * 0.5], atol=0.05)


def test_tied_orientations_are_all_kept_for_a_near_symmetric_footprint():
    from tissuetie.align import COARSE_KEEP
    from tissuetie.propose.footprint import coarse_candidates
    from tissuetie.tissue import TissueMask, TissueSettings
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
    assert COARSE_KEEP >= len(tied)


def test_a_wrong_reference_origin_is_not_tissue_verified():
    from tissuetie import keypoints as kp
    from tissuetie.propose import image_features as feat
    rng = np.random.default_rng(4)
    R, C = 3250.0, np.array([3500.0, 3500.0])
    pts = []
    for r, y in enumerate(np.arange(0, 2 * R, 100 * np.sqrt(3) / 2)):
        for x in np.arange((r % 2) * 50.0, 2 * R, 100.0):
            pts.append((x + C[0] - R, y + C[1] - R))
    layer = np.array(pts)
    layer = layer[np.hypot(*(layer - C).T) < R]
    L = C + rng.uniform(-R, R, (24000, 2))
    L = L[np.hypot(*(L - C).T) < R][:8000]
    img = L + [800.0, 600.0] + rng.normal(0, 1.5, L.shape)
    bad = rng.random(len(L)) < 0.3
    img[bad] = L[bad] + [800.0, 600.0] + rng.uniform(-800, 800, (bad.sum(), 2))
    declared = L + [106.0, 106.0]
    m = feat.Matches(declared, img, "identity", 1.0, "as given", 2.0)
    cands = feat.fit_candidates(m, 0)
    anchor = max(cands, key=lambda c: (c.evidence["n_inliers"], -c.evidence["fit_residual_p90_um"]))
    cons = kp.consensus(m, anchor.transform)
    r = kp.read(anchor.transform, m, cons, limit_um=28.0, layer_points=layer)
    assert r["tier"] != "tissue_verified"
