import pytest

from tissuetie import threads
from tissuetie.cli import main


def test_the_resolution_order_is_flag_then_variable_then_the_smallest_grant():
    env = {"TISSUETIE_THREADS": "5", "LSB_DJOB_NUMPROC": "4"}
    assert threads.resolve("2", env, affinity=8, cgroup=None, machine=64) == (2, "--threads")
    assert threads.resolve(None, env, affinity=8, cgroup=None, machine=64) == (5, "TISSUETIE_THREADS")
    assert threads.resolve(None, {"LSB_DJOB_NUMPROC": "4"}, affinity=8, cgroup=None, machine=64) == (4, "LSB_DJOB_NUMPROC")
    assert threads.resolve(None, {}, affinity=8, cgroup=3, machine=64) == (3, "cgroup quota")
    assert threads.resolve(None, {}, affinity=8, cgroup=None, machine=64) == (8, "process affinity")
    assert threads.resolve(None, {}, affinity=0, cgroup=None, machine=64) == (64, "core count")


@pytest.mark.parametrize("name", threads.SCHEDULER_VARIABLES)
def test_each_scheduler_variable_is_read(name):
    assert threads.resolve(None, {name: "6"}, affinity=32, cgroup=None, machine=64) == (6, name)


def test_the_first_set_scheduler_variable_wins_and_junk_is_ignored():
    env = {"LSB_DJOB_NUMPROC": "x", "SLURM_CPUS_PER_TASK": "7", "NSLOTS": "9"}
    assert threads.resolve(None, env, affinity=32, cgroup=None, machine=64) == (7, "SLURM_CPUS_PER_TASK")


def test_a_cgroup_quota_is_read_from_both_layouts(tmp_path):
    (tmp_path / "cpu.max").write_text("150000 100000\n")
    assert threads.cgroup_limit(tmp_path) == 2
    (tmp_path / "cpu.max").write_text("max 100000\n")
    assert threads.cgroup_limit(tmp_path) is None
    (tmp_path / "cpu.max").unlink()
    (tmp_path / "cpu").mkdir()
    (tmp_path / "cpu" / "cpu.cfs_quota_us").write_text("400000\n")
    (tmp_path / "cpu" / "cpu.cfs_period_us").write_text("100000\n")
    assert threads.cgroup_limit(tmp_path) == 4


def test_a_bad_flag_is_refused_with_the_action(capsys):
    with pytest.raises(threads.ThreadsError, match="reproducible"):
        threads.resolve("0")
    assert main(["--threads", "zero", "serve", "--no-browser"]) == 2
    assert "--threads needs a whole number" in capsys.readouterr().err


def test_applying_a_count_caps_the_pools(monkeypatch):
    import cv2

    for name in threads.POOL_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    threads.apply(1)
    import os

    assert all(os.environ[n] == "1" for n in threads.POOL_VARIABLES)
    if "GCD" not in cv2.getBuildInformation():
        assert cv2.getNumThreads() == 1


def test_a_large_level_is_reduced_in_bands_to_the_same_array_whatever_the_thread_count():
    import numpy as np

    from tissuetie import pyramid, threads

    rng = np.random.default_rng(0)
    level = rng.integers(0, 255, (1003, 1507, 3), dtype=np.uint8)
    saved = dict(threads.STATE)
    try:
        threads.STATE["threads"] = 1
        one, _ = pyramid._read_reduced(level, 0.25, 2.0, limit=10)
        threads.STATE["threads"] = 4
        four, um = pyramid._read_reduced(level, 0.25, 2.0, limit=10)
    finally:
        threads.STATE.update(saved)
    assert um == 2.0 and np.array_equal(one, four) and one.shape == (126, 189, 3)
    factor = 8
    pad = np.pad(level, ((0, -1003 % factor), (0, -1507 % factor), (0, 0)), mode="edge").astype(np.float64)
    want = np.rint(pad.reshape(126, factor, 189, factor, 3).mean(axis=(1, 3))).astype(np.uint8)
    assert np.array_equal(four, want)


def test_pmap_keeps_the_order_of_its_items_and_runs_serially_with_one_thread():
    from tissuetie import threads

    saved = dict(threads.STATE)
    try:
        threads.STATE["threads"] = 4
        assert threads.pmap(lambda v: v * v, range(20)) == [v * v for v in range(20)]
        threads.STATE["threads"] = None
        assert threads.pmap(lambda v: v + 1, [1, 2]) == [2, 3]
    finally:
        threads.STATE.update(saved)


def test_overlapping_reads_decode_each_tile_once_and_return_what_an_uncached_read_returns(tmp_path):
    import numpy as np
    import tifffile

    from tissuetie import pyramid

    rng = np.random.default_rng(1)
    raw = tmp_path / "s.tif"
    tifffile.imwrite(raw, rng.integers(0, 255, (1800, 2200, 3), dtype=np.uint8), photometric="rgb",
                     resolution=(1e4 / 0.5, 1e4 / 0.5), resolutionunit="CENTIMETER")
    pyramid.build_pyramid(raw, tmp_path / "s.ome.tiff", um_per_px_declared=0.5)
    with pyramid.open_pyramid(tmp_path / "s.ome.tiff") as pyr:
        calls = []
        real = pyr._decode_tile
        pyr._decode_tile = lambda level, ty, tx: (calls.append((level, ty, tx)), real(level, ty, tx))[1]
        first = pyr.read(100, 100, 900, 700)
        second = pyr.read(500, 300, 900, 700)
        decoded = len(calls)
        assert decoded == len(set(calls))
        pyr.set_tile_cache(0)
        assert np.array_equal(first, pyr.read(100, 100, 900, 700)) and np.array_equal(second, pyr.read(500, 300, 900, 700))
        pyr.set_tile_cache(512)
        calls.clear()
        pyr.read(100, 100, 900, 700)
        pyr.read(100, 100, 900, 700)
        assert len(calls) == len(set(calls)) and len(calls) < decoded


def test_the_fast_morphology_and_chroma_return_what_the_scipy_and_integer_versions_return():
    import numpy as np
    from scipy import ndimage

    from tissuetie import tissue

    rng = np.random.default_rng(2)
    base = ndimage.gaussian_filter(rng.random((700, 900)), 12) > 0.5
    base[100:140, 200:260] = True
    for r in (9.0, 20.0, 21.5):
        assert np.array_equal(tissue.dilate(base, r), ndimage.distance_transform_edt(~base) <= r)
        assert np.array_equal(tissue.erode(base, r), ndimage.distance_transform_edt(base) > r)
    img = rng.integers(0, 256, (300, 400, 3), dtype=np.uint8)
    a = img.astype(np.int16)
    assert np.array_equal(tissue.chroma(img), (a.max(axis=-1) - a.min(axis=-1)).astype(np.float32))
    old = (tissue.chroma(img) >= 30.0) & (img.max(axis=-1) > tissue.PADDING) & ~np.all(img > tissue.WHITE + 25, axis=-1)
    assert np.array_equal(tissue.stained(img, 30.0), old)


def test_an_overview_read_in_bands_equals_the_whole_image_reduction_apart_from_box_filter_ties(tmp_path, monkeypatch):
    import numpy as np
    import tifffile
    from PIL import Image

    from tissuetie import pyramid

    rng = np.random.default_rng(4)
    base = rng.integers(0, 255, (1100, 1500, 3), dtype=np.uint8)
    raw = tmp_path / "s.tif"
    tifffile.imwrite(raw, base, photometric="rgb", resolution=(1e4 / 0.5, 1e4 / 0.5), resolutionunit="CENTIMETER")
    pyramid.build_pyramid(raw, tmp_path / "s.ome.tiff", um_per_px_declared=0.5)
    monkeypatch.setattr(pyramid, "BIG_LEVEL_PIXELS", 1000)
    with pyramid.open_pyramid(tmp_path / "s.ome.tiff") as pyr:
        for target in (0.7, 1.37, 1.83):
            lvl = pyr.level_for(target)
            m = pyr.level_um_per_px(lvl)
            got = pyr.at_resolution(target)
            assert not got.flags.writeable and pyr.at_resolution(target) is got
            w, h = got.shape[1], got.shape[0]
            full = pyr._levels[lvl][:]
            box = (0, 0, w * target / m, h * target / m)
            if box[2] > full.shape[1] or box[3] > full.shape[0]:
                full = np.pad(full, ((0, max(0, int(np.ceil(box[3])) - full.shape[0])),
                                     (0, max(0, int(np.ceil(box[2])) - full.shape[1])), (0, 0)), constant_values=255)
            want = np.asarray(Image.fromarray(np.asarray(full)).resize((w, h), Image.Resampling.BOX, box=box))
            assert (np.abs(got.astype(int) - want.astype(int)).max(axis=-1) > 1).mean() <= 0.02


def test_a_level_that_is_a_whole_number_reduction_has_that_pixel_size_and_any_other_the_size_ratio_per_axis():
    from tissuetie.pyramid import Pyramid

    def fake(shapes):
        p = Pyramid.__new__(Pyramid)
        p.um_per_px, p.level_shapes = 0.25, shapes
        p.height, p.width = shapes[0]
        p.n_levels = len(shapes)
        return p

    halved = fake([(911, 1237), (456, 619), (228, 310), (114, 155)])
    assert [halved.level_um_per_px(i) for i in range(4)] == [0.25, 0.5, 1.0, 2.0]
    aperio = fake([(60222, 70534), (15056, 17634), (3764, 4409), (940, 1102)])
    assert [aperio.level_um_per_px_xy(i) for i in range(1, 4)] == [(1.0, 1.0), (4.0, 4.0), (16.0, 16.0)]
    other = fake([(911, 1237), (300, 400)])
    assert other.level_um_per_px_xy(1) == (pytest.approx(0.25 * 1237 / 400), pytest.approx(0.25 * 911 / 300))
    assert other.level_um_per_px_xy(1)[0] != other.level_um_per_px_xy(1)[1]


def test_component_filters_return_what_the_scipy_labelling_returns():
    import numpy as np
    from scipy import ndimage

    from tissuetie import tissue

    rng = np.random.default_rng(3)
    for density in (0.35, 0.55, 0.7):
        m = ndimage.binary_opening(rng.random((300, 400)) < density, iterations=1)
        lab, n = ndimage.label(m)
        sizes = np.bincount(lab.ravel())
        keep = sizes >= 12
        keep[0] = False
        assert np.array_equal(tissue._drop_small(m, 12), keep[lab])
        lab, n = ndimage.label(~m)
        sizes = np.bincount(lab.ravel())
        border = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
        fill = sizes <= 40
        fill[0] = False
        fill[border] = False
        assert np.array_equal(tissue._fill_holes(m, 40), m | fill[lab])


def test_a_ceil_halved_pyramid_has_the_power_of_two_factor_at_every_level_down_to_129_pixels():
    from tissuetie.pyramid import Pyramid

    sizes = [65537, 32769, 16385, 8193, 4097, 2049, 1025, 513, 257, 129]
    p = Pyramid.__new__(Pyramid)
    p.um_per_px, p.level_shapes = 0.5, [(s, s) for s in sizes]
    p.height = p.width = sizes[0]
    p.n_levels = len(sizes)
    assert [p.level_um_per_px_xy(i)[0] for i in range(len(sizes))] == [0.5 * 2 ** i for i in range(len(sizes))]
