import math
import os
from pathlib import Path

SCHEDULER_VARIABLES = ("LSB_DJOB_NUMPROC", "SLURM_CPUS_PER_TASK", "NSLOTS", "PBS_NP")
POOL_VARIABLES = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS",
                  "VECLIB_MAXIMUM_THREADS")


class ThreadsError(ValueError):
    pass


def _positive(text) -> int | None:
    try:
        n = int(str(text).strip())
    except ValueError:
        return None
    return n if n > 0 else None


def scheduler_limit(env) -> tuple[int, str] | None:
    for name in SCHEDULER_VARIABLES:
        n = _positive(env.get(name, ""))
        if n:
            return n, name
    return None


def affinity_limit() -> int | None:
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0))
    return None


def cgroup_limit(root: Path = Path("/sys/fs/cgroup")) -> int | None:
    v2 = root / "cpu.max"
    try:
        quota, period = v2.read_text().split()[:2]
        if quota != "max":
            return max(1, math.ceil(int(quota) / int(period)))
        return None
    except (OSError, ValueError):
        pass
    try:
        quota = int((root / "cpu" / "cpu.cfs_quota_us").read_text())
        period = int((root / "cpu" / "cpu.cfs_period_us").read_text())
        if quota > 0 and period > 0:
            return max(1, math.ceil(quota / period))
    except (OSError, ValueError):
        pass
    return None


def resolve(requested=None, env=None, affinity=None, cgroup=None, machine=None) -> tuple[int, str]:
    """The thread count and where it came from: --threads, then TISSUETIE_THREADS, then the smallest of the limits the
    machine grants (scheduler variable, process affinity, cgroup quota), then the machine's core count."""
    env = os.environ if env is None else env
    if requested is not None:
        n = _positive(requested)
        if n is None:
            raise ThreadsError(f"--threads needs a whole number of at least 1, got {requested!r}. Give --threads 1 for a "
                               "reproducible run.")
        return n, "--threads"
    n = _positive(env.get("TISSUETIE_THREADS", ""))
    if n:
        return n, "TISSUETIE_THREADS"
    limits = []
    sched = scheduler_limit(env)
    if sched:
        limits.append((sched[0], sched[1]))
    aff = affinity_limit() if affinity is None else affinity
    if aff:
        limits.append((aff, "process affinity"))
    cg = cgroup_limit() if cgroup is None else cgroup
    if cg:
        limits.append((cg, "cgroup quota"))
    cores = machine or os.cpu_count() or 1
    limits.append((cores, "core count"))
    return min(limits, key=lambda t: t[0])


def apply(n: int) -> None:
    for name in POOL_VARIABLES:
        os.environ[name] = str(n)
    try:
        import cv2

        cv2.setNumThreads(n)
    except ImportError:
        pass
    try:
        from threadpoolctl import threadpool_limits

        threadpool_limits(limits=n)
    except ImportError:
        pass


STATE = {"threads": None, "source": None}


def configure(requested=None) -> tuple[int, str]:
    n, source = resolve(requested)
    apply(n)
    STATE.update(threads=n, source=source)
    return n, source


def pmap(function, items) -> list:
    items = list(items)
    n = min(int(STATE.get("threads") or 1), len(items))
    if n <= 1:
        return [function(item) for item in items]
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(function, items))
