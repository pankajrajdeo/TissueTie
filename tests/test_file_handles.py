import gzip
import shutil
import weakref
from pathlib import Path

import numpy as np
import tifffile

from tissuetie.pyramid import build_pyramid


def _tracking(monkeypatch, module, name):
    live = []
    real = getattr(module, name)

    def tracked(*args, **kwargs):
        out = real(*args, **kwargs)
        live.append(weakref.ref(out))
        return out

    monkeypatch.setattr(module, name, tracked)
    return live


def _alive_when_removed(monkeypatch, live, suffix):
    seen = []
    real = Path.unlink

    def checked(self, *args, **kwargs):
        if self.name.endswith(suffix):
            seen.append(sum(ref() is not None for ref in live))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", checked)
    return seen


def test_no_memory_map_of_a_level_work_file_is_alive_when_the_file_is_removed(tmp_path, monkeypatch):
    img = (np.random.default_rng(1).random((1500, 1800, 3)) * 255).astype(np.uint8)
    tifffile.imwrite(tmp_path / "x.tif", img, photometric="rgb", resolution=(1e4 / 0.25, 1e4 / 0.25),
                     resolutionunit="CENTIMETER")
    live = _tracking(monkeypatch, np.lib.format, "open_memmap")
    seen = _alive_when_removed(monkeypatch, live, ".npy")
    build_pyramid(tmp_path / "x.tif", tmp_path / "x.ome.tiff", work_dir=tmp_path / "w")
    assert len(live) >= 2 and len(seen) == len(live) and seen == [0] * len(live)


def test_no_memory_map_of_an_unpacked_source_is_alive_when_the_copy_is_removed(tmp_path, monkeypatch):
    img = (np.random.default_rng(2).random((600, 700, 3)) * 255).astype(np.uint8)
    tifffile.imwrite(tmp_path / "x.tif", img, photometric="rgb", resolution=(1e4 / 0.25, 1e4 / 0.25),
                     resolutionunit="CENTIMETER")
    with open(tmp_path / "x.tif", "rb") as fin, gzip.open(tmp_path / "x.tif.gz", "wb") as fout:
        shutil.copyfileobj(fin, fout)
    live = _tracking(monkeypatch, tifffile, "memmap")
    seen = _alive_when_removed(monkeypatch, live, ".tif")
    build_pyramid(tmp_path / "x.tif.gz", tmp_path / "x.ome.tiff", work_dir=tmp_path / "w")
    assert len(live) == 1 and seen == [0]


class _FakeMsvcrt:
    LK_NBLCK = 2
    LK_UNLCK = 0

    def __init__(self, busy_for=0):
        self.busy_for = busy_for
        self.calls = []

    def locking(self, fd, mode, nbytes):
        self.calls.append((mode, nbytes))
        if mode == self.LK_NBLCK and self.busy_for > 0:
            self.busy_for -= 1
            raise OSError(36, "Resource deadlock avoided")


def test_where_fcntl_is_missing_the_lock_file_is_locked_through_msvcrt_retrying_while_it_is_busy_and_unlocked_after(
        tmp_path, monkeypatch):
    from tissuetie import files

    fake = _FakeMsvcrt(busy_for=3)
    monkeypatch.setattr(files, "fcntl", None)
    monkeypatch.setattr(files, "msvcrt", fake)
    with files.locked(tmp_path / "project.json"):
        assert fake.calls == [(fake.LK_NBLCK, 1)] * 4
    assert fake.calls[-1] == (fake.LK_UNLCK, 1) and len(fake.calls) == 5


def test_the_msvcrt_lock_is_released_when_the_body_raises(tmp_path, monkeypatch):
    import pytest

    from tissuetie import files

    fake = _FakeMsvcrt()
    monkeypatch.setattr(files, "fcntl", None)
    monkeypatch.setattr(files, "msvcrt", fake)
    with pytest.raises(RuntimeError):
        with files.locked(tmp_path / "project.json"):
            raise RuntimeError("boom")
    assert fake.calls == [(fake.LK_NBLCK, 1), (fake.LK_UNLCK, 1)]
