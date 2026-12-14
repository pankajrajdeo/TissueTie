import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

SRC = Path(os.environ.get("TISSUETIE_SRC") or ROOT / "src")

import real_project


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def head() -> str:
    out = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", "src", "web"], capture_output=True, text=True).stdout.strip()
    return out.stdout.strip() + (" with uncommitted changes under src or web" if dirty else "")


def wait_listening(port: int, seconds: float = 30) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.2)
    raise SystemExit("the server did not start")


def start(project: Path, port: int, token: str, config: Path, static: Path | None) -> subprocess.Popen:
    code = (
        "import sys, uvicorn; from pathlib import Path; "
        "from tissuetie.serve.app import create_app; from tissuetie.serve import projects; "
        f"app = create_app(token={token!r}, port={port}, static={str(static) if static else None!r}); "
        f"projects.open_project({str(project)!r}); "
        f"uvicorn.run(app, host='127.0.0.1', port={port}, log_level='warning')"
    )
    env = {**os.environ, "PYTHONPATH": str(SRC), "TISSUETIE_CONFIG_DIR": str(config)}
    return subprocess.Popen([sys.executable, "-c", code], env=env)


def main() -> int:
    ap = argparse.ArgumentParser(description="Run the contract check against the real server on a small project built by the real pipeline.")
    ap.add_argument("--keep", action="store_true", help="leave the server running after the check and print how to reach it")
    ap.add_argument("--work", default=None, help="folder for the project (default: a temporary folder)")
    ap.add_argument("--static", default=None, help="the built app to serve (default: web/dist if present)")
    args = ap.parse_args()
    work = Path(args.work or tempfile.mkdtemp(prefix="tissuetie-contract-"))
    print(f"commit {head()}; package from {SRC}")
    print(f"building a project in {work} with the real pipeline")
    made = real_project.build(work / "data")
    inputs = work / "inputs.json"
    inputs.write_text(json.dumps(made["inputs"]))
    static = Path(args.static) if args.static else (ROOT / "web" / "dist" if (ROOT / "web" / "dist" / "index.html").is_file() else None)
    port, token = free_port(), secrets.token_urlsafe(24)
    server = start(made["project"], port, token, work / "config", static)
    try:
        wait_listening(port)
        url = f"http://127.0.0.1:{port}"
        run = subprocess.run(["node", str(ROOT / "web" / "dev" / "smoke.mjs"), url, "--token", token, "--inputs", str(inputs)])
        print(f"contract check {'passed' if run.returncode == 0 else 'FAILED'} on commit {head()}")
        if args.keep and run.returncode == 0:
            print(f"server left running on {url}/t/{token}/ (pid {server.pid}); stop it with kill {server.pid}")
            Path(work / "server.pid").write_text(str(server.pid))
            return 0
        return run.returncode
    finally:
        if not args.keep:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    raise SystemExit(main())
