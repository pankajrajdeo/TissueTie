import numpy as np

from tissuetie import polish


def _reference(rows, family):
    centre = rows[:, :2].mean(axis=0)
    xy = rows[:, :2] - centre
    target = np.r_[rows[:, 2], rows[:, 3]]
    design = polish._design(xy, family)
    count = np.r_[rows[:, 4], rows[:, 4]]
    robust = np.ones(len(target))
    for _ in range(polish.HUBER_ITERATIONS):
        w = count * robust
        sw = np.sqrt(w)
        solution = np.linalg.lstsq(design * sw[:, None], target * sw, rcond=None)[0]
        resid = target - design @ solution
        scale = max(1.4826 * np.median(np.abs(resid - np.median(resid))), 1e-6)
        z = np.abs(resid) / (polish.HUBER_K * scale)
        robust = np.where(z <= 1.0, 1.0, 1.0 / np.maximum(z, 1e-12))
    return solution, centre


def _rows(seed=0, n=40, outliers=4):
    rng = np.random.default_rng(seed)
    xy = rng.uniform(0, 3000, (n, 2))
    shift = np.c_[1.5 + 1e-4 * xy[:, 0], -0.8 + 2e-4 * xy[:, 1]] + rng.normal(0, 0.2, (n, 2))
    shift[:outliers] += rng.normal(0, 12, (outliers, 2))
    return np.c_[xy, shift, rng.integers(20, 300, n).astype(float)]


def test_the_robust_weight_enters_the_least_squares_once_not_squared():
    rows = _rows()
    for family in ("translation", "similarity", "affine"):
        solution, centre = _reference(rows, family)
        got = polish.fit_correction(rows, family)
        linear = {"translation": np.zeros((2, 2)),
                  "similarity": np.array([[solution[2], -solution[3]] if len(solution) > 3 else [0, 0], [solution[3], solution[2]] if len(solution) > 3 else [0, 0]]),
                  "affine": np.array([[solution[2], solution[3]], [solution[4], solution[5]]]) if len(solution) > 5 else None}[family]
        assert np.allclose(got[:2, :2], np.eye(2) + linear, atol=1e-9)
        assert np.allclose(got[:2, 2], solution[:2] - linear @ centre, atol=1e-6)


def test_a_zero_residual_fit_divides_by_nothing():
    xy = np.random.default_rng(1).uniform(0, 3000, (20, 2))
    rows = np.c_[xy, np.full(20, 2.0), np.full(20, -1.0), np.full(20, 50.0)]
    with np.errstate(divide="raise", invalid="raise"):
        got = polish.fit_correction(rows, "translation")
    assert np.allclose(got[:2, 2], [2.0, -1.0]) and np.allclose(got[:2, :2], np.eye(2))
