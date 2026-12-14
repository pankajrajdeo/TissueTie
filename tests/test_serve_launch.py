import socket
import threading

from tissuetie.cli import main, parser
from tissuetie.serve import static as static_module
from tissuetie.serve.run import open_when_listening


def test_serve_takes_the_project_as_an_argument_and_opens_the_browser_unless_told_not_to():
    a = parser().parse_args(["serve", "proj"])
    assert a.project == "proj" and a.no_browser is False
    assert parser().parse_args(["serve", "proj", "--no-browser"]).no_browser is True
    b = parser().parse_args(["review", "proj"])
    assert b.run is a.run and b.project == "proj"


def test_review_without_a_project_is_refused_with_the_action(capsys):
    assert main(["review"]) == 2
    assert "needs a project folder" in capsys.readouterr().err


def test_serve_without_a_built_app_says_how_to_build_it(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(static_module, "packaged", lambda: tmp_path / "none")
    monkeypatch.setattr(static_module, "checkout", lambda: tmp_path / "none2")
    monkeypatch.setattr(static_module, "source_checkout", lambda: tmp_path)
    assert main(["serve", "--no-browser"]) == 2
    err = capsys.readouterr().err
    assert "holds no built review app" in err and str(tmp_path) in err and "python tools/package_web.py --build" in err and "Node 18" in err
    assert "optional" in err and "Traceback" not in err and "release wheel" not in err and "copy web/dist" not in err


def test_serve_from_an_installed_wheel_without_the_app_says_the_wheel_has_none(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(static_module, "packaged", lambda: tmp_path / "none")
    monkeypatch.setattr(static_module, "checkout", lambda: tmp_path / "none2")
    monkeypatch.setattr(static_module, "source_checkout", lambda: None)
    assert main(["serve", "--no-browser"]) == 2
    err = capsys.readouterr().err
    assert "built without the review app" in err and "package_web" not in err and "pnpm" not in err


def test_the_default_static_folder_is_found_when_present(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<html></html>")
    monkeypatch.setattr(static_module, "packaged", lambda: tmp_path)
    assert static_module.find() == tmp_path


def test_the_browser_is_opened_only_when_the_port_listens():
    opened = []
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        open_when_listening(port, "http://127.0.0.1/x", opener=opened.append, wait_s=5).join(6)
    assert opened == ["http://127.0.0.1/x"]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    opened.clear()
    open_when_listening(port, "never", opener=opened.append, wait_s=0.5).join(3)
    assert opened == []
