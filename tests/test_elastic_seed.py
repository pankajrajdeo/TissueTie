import numpy as np
import pytest

pytest.importorskip("itk")

from scipy.ndimage import gaussian_filter, shift

from tissuetie.propose import elastic


@pytest.fixture(scope="module")
def pair():
    rng = np.random.default_rng(0)
    base = gaussian_filter(rng.random((160, 160)), 3)
    base = ((base - base.min()) / (base.max() - base.min()) * 255).astype(np.float32)
    return base, shift(base, (2.3, -1.7), order=1, mode="nearest").astype(np.float32), np.ones(base.shape, bool)


def test_the_same_seed_gives_the_same_field_at_any_thread_count_and_another_seed_gives_another(pair):
    a = elastic._register(*pair, 4.0, seed=0, threads=1)
    assert np.array_equal(a, elastic._register(*pair, 4.0, seed=0, threads=1))
    assert np.array_equal(a, elastic._register(*pair, 4.0, seed=0, threads=4))
    assert not np.array_equal(a, elastic._register(*pair, 4.0, seed=7, threads=1))


def test_the_registration_is_handed_the_seed_and_the_thread_cap(pair, monkeypatch):
    import itk

    seen = {}

    def spy(fixed, moving, parameter_object, **kw):
        seen["kw"] = kw
        seen["maps"] = [parameter_object.GetParameterMap(i) for i in range(2)]
        raise RuntimeError("stop")

    monkeypatch.setattr(itk, "elastix_registration_method", spy)
    with pytest.raises(RuntimeError):
        elastic._register(*pair, 4.0, seed=3, threads=2)
    assert seen["kw"]["number_of_threads"] == 2
    assert all(m["RandomSeed"] == ("3",) and m["MaximumNumberOfThreads"] == ("2",) for m in seen["maps"])
