import os
import re
import shlex
import socket
import subprocess
import sys
import time
import tomllib
import urllib.request
from pathlib import Path

import pytest

import docblocks
from tissuetie.serve import static as static_module

TUTORIAL = Path(__file__).resolve().parents[1] / "docs" / "TUTORIAL.md"


@pytest.fixture
def shim(tmp_path, monkeypatch):
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "tissuetie").write_text(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" -m tissuetie.cli "$@"\n')
    (folder / "tissuetie").chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    return work


def lines_of(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.strip()]


def shown_in(expected: list[str], actual: list[str], where: str) -> None:
    for line in expected:
        pieces = line.split("...")
        found = False
        for got in actual:
            at, ok = 0, True
            for piece in pieces:
                at = got.find(piece, at)
                if at < 0:
                    ok = False
                    break
                at += len(piece)
            found = found or ok
        assert found, f"{where}: the tutorial shows\n{line}\nand no line of the output matches it:\n" + "\n".join(actual)


def run_serve(code: str, where: str) -> list[str]:
    argv = shlex.split(code)
    assert argv[:2] == ["tissuetie", "serve"] and "--port" not in argv, where
    proc = subprocess.Popen([sys.executable, "-m", "tissuetie.cli", *argv[1:]], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        first = proc.stdout.readline().strip()
        assert first.startswith("tissuetie serve: http://127.0.0.1:"), f"{where}: {first!r} {proc.poll()}"
        url = first.split(": ", 1)[1]
        port = int(re.search(r"127\.0\.0\.1:(\d+)", url).group(1))
        end = time.monotonic() + 30
        while time.monotonic() < end:
            with socket.socket() as s:
                s.settimeout(0.3)
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.2)
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
        with opener.open(url, timeout=20) as reply:
            assert reply.status == 200 and b"<html" in reply.read(2000).lower()
        return [first]
    finally:
        proc.terminate()
        proc.wait(timeout=20)


def test_every_shell_block_of_the_tutorial_runs_and_prints_what_it_shows(shim):
    bash = docblocks.git_bash()
    if bash is None:
        pytest.skip("the tutorial's shell blocks need a POSIX shell and Git Bash is not installed on this Windows machine")
    listed = docblocks.blocks(TUTORIAL, runnable=False)
    ran = skipped = 0
    for index, (language, code, line) in enumerate(listed):
        if language != "bash":
            continue
        where = f"TUTORIAL.md:{line}"
        info = TUTORIAL.read_text().splitlines()[line - 1]
        if "untested" in info:
            skipped += 1
            continue
        if code.lstrip().startswith("tissuetie serve"):
            if not any((f / "index.html").is_file() for f in (static_module.packaged(), static_module.checkout())):
                pytest.skip("the review app is not built; see step 1 of the tutorial")
            output = run_serve(code, where)
        else:
            done = subprocess.run([bash, "-e", "-c", code], capture_output=True, text=True)
            assert done.returncode == 0, f"{where}\n{done.stdout}\n{done.stderr}"
            output = lines_of(done.stdout + "\n" + done.stderr)
        if sys.platform == "win32":
            output = [line.replace("\\", "/") for line in output]
        ran += 1
        follows = listed[index + 1] if index + 1 < len(listed) else None
        if follows and follows[0] == "text":
            shown_in(lines_of(follows[1]), output, where)
    assert ran >= 8 and skipped == 1


def test_the_one_block_that_is_not_run_installs_an_extra_that_exists():
    [(language, code, line)] = [b for b in docblocks.blocks(TUTORIAL, runnable=False) if b[0] == "bash"
                                and "untested" in TUTORIAL.read_text().splitlines()[b[2] - 1]]
    extras = tomllib.loads((TUTORIAL.parents[1] / "pyproject.toml").read_text())["project"]["optional-dependencies"]
    wanted = re.findall(r'\[([a-z0-9,]+)\]', code)
    assert wanted and all(name in extras for group in wanted for name in group.split(","))


def test_the_tutorial_uses_only_the_demo_and_plain_words():
    text = TUTORIAL.read_text()
    assert "—" not in text and "–" not in text
    assert "tissuetie demo MY_DEMO" in text
    for banned in ("powerful", "seamless", "effortless", "simply", "just "):
        assert banned not in text.lower()
    readme = (TUTORIAL.parents[1] / "README.md").read_text()
    start = readme.index("## Quick start")
    quick = readme[start:readme.index("\n## ", start + 1)]
    assert "tissuetie demo" in quick.split("```")[1] and "(docs/TUTORIAL.md)" in quick


def test_the_readme_lists_every_extra_and_the_tools_needed_to_build_the_review_app():
    text = (TUTORIAL.parents[1] / "README.md").read_text()
    start = text.index("## Install")
    install = text[start:text.index("\n## ", start + 1)]
    for extra in ("app", "elastic", "h5ad", "anndata", "all"):
        assert f'pip install -e ".[{extra}]"' in install
    assert "Node 18" in install and "pnpm" in install and "python tools/package_web.py --build" in install
    assert "pnpm --dir web install" not in install


def test_the_readme_checks_an_existing_alignment_before_it_aligns_and_the_tutorial_runs_that_command():
    readme = (TUTORIAL.parents[1] / "README.md").read_text()
    start = readme.index("## Quick start")
    quick = readme[start:readme.index("\n## ", start + 1)]
    commands = [line.strip() for block in quick.split("```")[1::2] for line in block.splitlines() if line.strip().startswith("tissuetie ")]
    checks = [c for c in commands if c.startswith("tissuetie check ")]
    aligns = [c for c in commands if c.startswith("tissuetie align ")]
    assert len(checks) == 2 and aligns
    assert quick.index(checks[0]) < quick.index(aligns[0])
    assert "--molecular XENIUM_FOLDER" in checks[0] and "--image" in checks[0]
    ran = [code.strip() for language, code, line in docblocks.blocks(TUTORIAL, runnable=False) if language == "bash"]
    assert any(checks[1] == block or checks[1] in block.splitlines() for block in ran)
