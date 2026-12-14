import sys

import pytest

from tissuetie import memory, workflow


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="glibc only")
def test_the_arena_limit_is_applied_once_and_can_be_declined(monkeypatch):
    monkeypatch.delenv("MALLOC_ARENA_MAX", raising=False)
    monkeypatch.setattr(memory, "_done", False)
    monkeypatch.setenv(memory.OPT_OUT, "1")
    assert memory.tune() is False
    monkeypatch.delenv(memory.OPT_OUT)
    assert memory.tune() is True
    assert memory.tune() is False


def test_off_linux_nothing_is_changed(monkeypatch):
    monkeypatch.setattr(memory, "_done", False)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert memory.tune() is False


def test_the_allocator_is_changed_only_by_the_command_line(monkeypatch, tmp_path):
    from tissuetie import cli

    calls = []
    monkeypatch.setattr(memory, "tune", lambda: calls.append(1))
    assert "memory" not in vars(workflow)
    monkeypatch.setattr(cli.threads, "configure", lambda n: (_ for _ in ()).throw(RuntimeError("stop")))
    assert cli.main(["align", str(tmp_path), "--image", str(tmp_path / "x.tif"), "--um-per-px", "0.2", "--out", str(tmp_path / "o")]) != 0
    assert calls == [1]
