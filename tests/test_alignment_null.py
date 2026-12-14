import numpy as np
import pytest

W_UM, M_UM = 160.0, 40.0


def _nuclei_field(rng, rho):
    return rng.uniform(-M_UM, W_UM + M_UM, (rng.poisson(rho * (W_UM + 2 * M_UM) ** 2), 2))


@pytest.mark.parametrize("rho", [0.003, 0.01])
def test_independent_landmarks_are_almost_never_a_window_within_the_nucleus_limit(rho):
    from tissuetie.offsets import MEASURED, window_offset

    rng = np.random.default_rng(int(rho * 1e4))
    for n in (60, 100, 200):
        within, trials = 0, 120
        for _ in range(trials):
            r = window_offset([(_nuclei_field(rng, rho), rng.uniform(0, W_UM, (n, 2)), 0.0, 0.0)])
            within += r["state"] == MEASURED and r["err"] <= 3.0
        assert within / trials <= 0.02, (rho, n, within)


@pytest.mark.parametrize("rho", [0.003, 0.01])
def test_independent_landmarks_pass_the_tissue_limit_at_most_rarely_when_dense_enough(rho):
    from tissuetie.offsets import MEASURED, window_offset

    rng = np.random.default_rng(int(rho * 1e4) + 1)
    within, trials = 0, 150
    for _ in range(trials):
        r = window_offset([(_nuclei_field(rng, rho), rng.uniform(0, W_UM, (100, 2)), 0.0, 0.0)])
        within += r["state"] == MEASURED and r["err"] <= 28.0
    assert within / trials <= 0.06, (rho, within)


def _rows(rng, angle, spacing=30.0, step=8.0):
    t = np.deg2rad(angle)
    u, v = np.array([np.cos(t), np.sin(t)]), np.array([-np.sin(t), np.cos(t)])
    centre = np.array([W_UM / 2, W_UM / 2])
    a = np.arange(-200, 200, step)
    nuc = np.concatenate([centre + np.outer(a + rng.uniform(0, step), u) + k * spacing * v for k in range(-7, 8)])
    nuc = nuc[(np.abs(nuc - centre) <= W_UM / 2 + M_UM).all(axis=1)]
    lm = np.concatenate([centre + np.outer(rng.uniform(-200, 200, 30), u) + k * spacing * v for k in range(-7, 8)])
    lm = lm[(lm >= 0).all(axis=1) & (lm < W_UM).all(axis=1)]
    return nuc, lm[rng.choice(len(lm), min(40, len(lm)), replace=False)]


def test_the_chance_control_does_not_depend_on_orientation():
    from tissuetie.offsets import MEASURED, window_offset

    rates = {}
    for angle in (0, 45, 90, 135):
        rng = np.random.default_rng(angle)
        ok = 0
        for _ in range(40):
            nuc, lm = _rows(rng, angle)
            r = window_offset([(nuc, lm, 0.0, 0.0)])
            ok += r["state"] == MEASURED
        rates[angle] = ok / 40
    assert max(rates.values()) - min(rates.values()) <= 0.2, rates


def test_a_large_systematic_error_is_not_within_the_nucleus_limit():
    from tissuetie.offsets import MEASURED, window_offset

    rng = np.random.default_rng(11)
    errs = []
    for _ in range(20):
        nuc = _nuclei_field(rng, 0.006)
        inside = nuc[(nuc >= 0).all(axis=1) & (nuc < W_UM).all(axis=1)]
        pts = inside - np.array([12.0, -9.0])
        r = window_offset([(nuc, pts, 0.0, 0.0)])
        errs.append(r["err"] if r["state"] == MEASURED else float("inf"))
    assert np.median(errs) > 10.0 and np.quantile(errs, 0.1) > 3.0, errs


def test_an_exact_window_is_measured_at_a_fraction_of_a_micrometre():
    from tissuetie.offsets import MEASURED, window_offset

    rng = np.random.default_rng(5)
    for _ in range(10):
        nuc = _nuclei_field(rng, 0.006)
        inside = nuc[(nuc >= 0).all(axis=1) & (nuc < W_UM).all(axis=1)]
        r = window_offset([(nuc, inside + rng.normal(0, 0.3, inside.shape), 0.0, 0.0)])
        assert r["state"] == MEASURED and r["err"] < 0.5, r
