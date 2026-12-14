import http.client
import os
import re
import shutil
import subprocess
import sys
import sysconfig
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "tissuetie" / "serve" / "static" / "index.html"

pytestmark = pytest.mark.skipif(shutil.which("uv") is None or not STATIC.is_file(),
                                reason="needs uv and a built review app (python tools/package_web.py)")


def test_the_installed_wheel_serves_the_review_app(tmp_path):
    scratch = tmp_path / "wheel_env"
    source = tmp_path / "source"
    shutil.copytree(ROOT / "src", source / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
    for name in ("pyproject.toml", "README.md", "LICENSE"):
        if (ROOT / name).is_file():
            shutil.copy(ROOT / name, source / name)
    built = subprocess.run(["uv", "build", "--wheel", "--out-dir", str(tmp_path / "dist"), str(source)], capture_output=True, text=True)
    if built.returncode != 0 and re.search(r"Failed to fetch|error sending request|Connect|Could not resolve|No solution found when resolving",
                                          built.stderr):
        pytest.skip("the build backend could not be fetched (offline): " + built.stderr.strip().splitlines()[-1][:200])
    assert built.returncode == 0, built.stderr[-600:]
    wheel = next((tmp_path / "dist").glob("tissuetie-*.whl"))
    subprocess.run(["uv", "venv", "--python", sys.executable, str(scratch)], check=True,
                   capture_output=True)
    py = scratch / "bin" / "python"
    env = {**os.environ, "PYTHONPATH": sysconfig.get_paths()["purelib"]}
    subprocess.run(["uv", "pip", "install", "--python", str(py), "--no-deps", str(wheel)], check=True, capture_output=True)
    where = subprocess.run([str(py), "-c", "import tissuetie.serve.static as s; print(s.find())"], capture_output=True,
                           text=True, cwd=tmp_path, env=env)
    assert where.returncode == 0, where.stderr
    assert str(scratch) in where.stdout, where.stdout
    proc = subprocess.Popen([str(scratch / "bin" / "tissuetie"), "serve", "--no-browser", "--port", "0"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=tmp_path, env=env)
    try:
        line = proc.stdout.readline()
        m = re.search(r"http://127\.0\.0\.1:(\d+)(/t/[\w-]+/)", line)
        assert m, line + (proc.stderr.read() if proc.poll() is not None else "")
        port, token_path = int(m.group(1)), m.group(2)
        for _ in range(50):
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", token_path.rstrip("/"))
                first = conn.getresponse()
                break
            except OSError:
                time.sleep(0.2)
        assert first.status == 303
        cookie = first.getheader("set-cookie").split(";")[0]
        first.read()
        conn.request("GET", "/", headers={"Cookie": cookie})
        page = conn.getresponse()
        body = page.read().decode()
        assert page.status == 200 and '<div id="root">' in body and "TissueTie" in body
        asset = re.search(r'src="(/assets/[^"]+\.js)"', body).group(1)
        conn.request("GET", asset, headers={"Cookie": cookie})
        js = conn.getresponse()
        assert js.status == 200 and len(js.read()) > 1000
    finally:
        proc.terminate()
        proc.wait(timeout=10)
