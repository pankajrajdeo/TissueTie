import datetime
import hashlib
import importlib.metadata
import os
import sys
from pathlib import Path

PARTIAL_BYTES = 64 * 2**20
DEFAULT_LIMIT_BYTES = 2 * 2**30
CHUNK = 8 * 2**20
PACKAGES = ("tissuetie", "numpy", "scipy", "pandas", "pillow", "tifffile", "zarr", "imagecodecs", "pydantic", "pyyaml",
            "opencv-python-headless", "pyarrow", "threadpoolctl", "itk-elastix", "fastapi", "uvicorn")
CONTEXT = {"command": None, "by": None}


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def set_by(name: str | None) -> None:
    CONTEXT["by"] = name


def user_name() -> str:
    return CONTEXT["by"] or os.environ.get("USER") or os.environ.get("USERNAME") or "operator"


def set_command(argv) -> None:
    CONTEXT["command"] = ["tissuetie", *[str(a) for a in argv]]


def command_line() -> list[str]:
    return CONTEXT["command"] or ["tissuetie", "serve"]


def _sha(handle, nbytes: int | None) -> str:
    h = hashlib.sha256()
    left = nbytes
    while left is None or left > 0:
        block = handle.read(CHUNK if left is None else min(CHUNK, left))
        if not block:
            break
        h.update(block)
        left = None if left is None else left - len(block)
    return h.hexdigest()


def digest(path, mode: str = "auto", limit_bytes: int = DEFAULT_LIMIT_BYTES, known: dict | None = None) -> dict:
    path = Path(path)
    st = path.stat()
    out = {"path": str(path.resolve()), "size": st.st_size,
           "modified": datetime.datetime.fromtimestamp(st.st_mtime, datetime.timezone.utc).replace(microsecond=0).isoformat()}
    if known and known.get("size") == out["size"] and known.get("modified") == out["modified"] and \
            (known.get("scope") == "full" or mode != "full"):
        return known
    partial = mode != "full" and st.st_size > limit_bytes and st.st_size > 2 * PARTIAL_BYTES
    with open(path, "rb") as fh:
        if not partial:
            out.update(scope="full", sha256=_sha(fh, None))
        else:
            first = _sha(fh, PARTIAL_BYTES)
            fh.seek(st.st_size - PARTIAL_BYTES)
            out.update(scope="partial", sha256=None, sha256_first_64MB=first, sha256_last_64MB=_sha(fh, PARTIAL_BYTES),
                       note=f"partial: the file is over {limit_bytes / 2**30:g} GB, so size, modification time and the "
                            "SHA-256 of its first and last 64 MB are recorded; run with --hash full for the whole file")
    return out


def versions() -> dict:
    out = {"python": sys.version.split()[0]}
    for name in PACKAGES:
        try:
            out[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            continue
    return out


def inputs_of(paths, mode: str = "auto", limit_bytes: int = DEFAULT_LIMIT_BYTES, previous: list | None = None) -> list[dict]:
    known = {p["path"]: p for p in previous or []}
    seen, out = set(), []
    for p in paths:
        if p is None:
            continue
        p = Path(p)
        if not p.is_file() or str(p.resolve()) in seen:
            continue
        seen.add(str(p.resolve()))
        out.append(digest(p, mode, limit_bytes, known.get(str(p.resolve()))))
    return out


def run_record(*, seed, settings: dict, threads: dict, hash_mode: str, hash_limit_gb: float) -> dict:
    return {"at": now(), "by": user_name(), "command": command_line(), "seed": seed, "settings": settings,
            "threads": threads, "hash": {"mode": hash_mode, "limit_gb": hash_limit_gb}, "versions": versions()}


def history_entry(kind: str, by: str, why: str | None, doc: dict, replaced_decision: dict | None = None) -> dict:
    entry = {"at": now(), "kind": kind, "by": by, "why": why or {"align": "automatic alignment", "re-run": "aligned again",
                                                                  "correction": "manual correction"}.get(kind, kind),
             "tier": doc.get("tier"), "residual_um": doc.get("residual_um"), "source": doc.get("source"),
             "proposer": doc.get("proposer"), "matrix": doc.get("matrix"), "warp": bool(doc.get("warp"))}
    if replaced_decision:
        entry["replaced_decision"] = replaced_decision
    return entry
