import contextlib
import sys
import threading
import time

try:
    import resource
except ImportError:
    resource = None

_LOCK = threading.Lock()
_STAGES: dict = {}


def _rss_mb() -> float | None:
    if resource is None:
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1 << 20) if sys.platform == "darwin" else peak / 1024, 1)


def reset() -> None:
    with _LOCK:
        _STAGES.clear()


@contextlib.contextmanager
def stage(name: str):
    started = time.perf_counter()
    try:
        yield
    finally:
        spent = time.perf_counter() - started
        with _LOCK:
            row = _STAGES.setdefault(name, {"stage": name, "wall_s": 0.0, "calls": 0, "rss_mb_at_end": 0.0})
            row["wall_s"] += spent
            row["calls"] += 1
            row["rss_mb_at_end"] = _rss_mb()


def add(name: str, seconds: float) -> None:
    with _LOCK:
        row = _STAGES.setdefault(name, {"stage": name, "wall_s": 0.0, "calls": 0, "rss_mb_at_end": 0.0})
        row["wall_s"] += seconds
        row["calls"] += 1
        row["rss_mb_at_end"] = _rss_mb()


def stages() -> list:
    with _LOCK:
        return [{**r, "wall_s": round(r["wall_s"], 2)} for r in _STAGES.values()]
