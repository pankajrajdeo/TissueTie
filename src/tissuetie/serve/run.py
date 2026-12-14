import secrets
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

from .app import create_app


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def open_when_listening(port: int, url: str, opener=webbrowser.open, wait_s: float = 15.0) -> threading.Thread:
    def run():
        end = time.monotonic() + wait_s
        while time.monotonic() < end:
            with socket.socket() as s:
                s.settimeout(0.2)
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    opener(url)
                    return
            time.sleep(0.1)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def serve(port: int = 0, static: Path | None = None, project: Path | None = None, out=None, browser: bool = False) -> int:
    import uvicorn

    out = out or sys.stdout
    port = port or free_port()
    token = secrets.token_urlsafe(24)
    app = create_app(token=token, port=port, static=static)
    if project is not None:
        from . import projects

        projects.open_project(str(project))
    url = f"http://127.0.0.1:{port}/t/{token}/"
    print(f"tissuetie serve: {url}", file=out, flush=True)
    print("Open this address once; it sets the access token in your browser. The server listens on this machine only.",
          file=out, flush=True)
    if browser:
        open_when_listening(port, url)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    return 0
