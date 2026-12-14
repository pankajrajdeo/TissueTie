import numpy as np

from tissuetie import pyramid
from tissuetie.pyramid import PlainImage


def _single_level(h=900, w=1200, um=0.5):
    img = (np.random.default_rng(0).random((h, w, 3)) * 255).astype(np.uint8)
    pyr = PlainImage(img, um)
    pyr._levels = pyr._levels[:1]
    pyr.level_shapes = pyr.level_shapes[:1]
    pyr.n_levels = 1
    return pyr


def test_a_view_of_a_single_level_slide_is_read_in_bands(monkeypatch):
    pyr = _single_level()
    whole = pyr.read_um(0, 0, 600.0, 450.0, 60, 45)
    monkeypatch.setattr(pyramid, "BIG_LEVEL_PIXELS", 50_000)
    sizes = []
    real = pyr.read

    def spy(x, y, w, h, level=0):
        sizes.append(w * h)
        return real(x, y, w, h, level)

    monkeypatch.setattr(pyr, "read", spy)
    banded = pyr.read_um(0, 0, 600.0, 450.0, 60, 45)
    assert max(sizes) <= 128 * 1200 and len(sizes) > 1
    assert banded.shape == whole.shape and np.abs(banded.astype(int) - whole.astype(int)).mean() < 2.0
