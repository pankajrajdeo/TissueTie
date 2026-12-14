from pathlib import Path


def checkout() -> Path | None:
    root = Path(__file__).resolve().parents[2]
    return root if (root / "pyproject.toml").is_file() and (root / "src" / "tissuetie").is_dir() else None


def install_hint(extra: str) -> str:
    root = checkout()
    if root is not None:
        return f'pip install -e ".[{extra}]" (run in the TissueTie checkout, {root})'
    return f'pip install "tissuetie[{extra}]"'
