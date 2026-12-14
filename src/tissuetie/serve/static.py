from pathlib import Path

from ..hints import checkout as source_checkout

BUILD = "python tools/package_web.py --build"


class StaticMissing(RuntimeError):
    pass


def packaged() -> Path:
    return Path(__file__).resolve().parent / "static"


def checkout() -> Path:
    return Path(__file__).resolve().parents[3] / "web" / "dist"


def find(explicit: str | Path | None = None) -> Path:
    if explicit is not None:
        folder = Path(explicit)
        if not (folder / "index.html").is_file():
            raise StaticMissing(f"{folder} holds no index.html. Give the review app's build folder (web/dist), or leave "
                                "--static out to use the one installed with the package.")
        return folder
    for folder in (packaged(), checkout()):
        if (folder / "index.html").is_file():
            return folder
    if source_checkout() is not None:
        raise StaticMissing(f"This checkout holds no built review app. Run `{BUILD}` in "
                            f"{source_checkout()}; it needs Node 18 or newer and pnpm. The review app is optional: align, "
                            "check, apply and export work without it.")
    raise StaticMissing("This installation was built without the review app, so the browser has nothing to open. align, "
                        "check, apply and export work without it.")
