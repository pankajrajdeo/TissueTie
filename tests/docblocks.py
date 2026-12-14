import os
import shutil
import sys
from pathlib import Path

RUNNABLE = {"python": "python", "bash": "bash", "r": "r", "snakemake": "snakemake"}


def git_bash() -> str | None:
    if sys.platform != "win32":
        return "bash"
    roots = [Path(os.environ[name]) / "Git" for name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA") if name in os.environ]
    git = shutil.which("git")
    if git:
        roots.append(Path(git).resolve().parent.parent)
    for root in roots:
        for relative in ("bin/bash.exe", "usr/bin/bash.exe"):
            if (root / relative).is_file():
                return str(root / relative)
    return None


def blocks(path: Path, runnable: bool = True) -> list[tuple[str, str, int]]:
    found, lines, i = [], Path(path).read_text().splitlines(), 0
    while i < len(lines):
        if lines[i].startswith("```") and len(lines[i]) > 3:
            info = lines[i][3:].split()
            start, body = i + 1, []
            i += 1
            while lines[i] != "```":
                body.append(lines[i])
                i += 1
            if info and (not runnable or (info[0] in RUNNABLE and "untested" not in info[1:])):
                found.append((info[0], "\n".join(body) + "\n", start))
        i += 1
    return found
