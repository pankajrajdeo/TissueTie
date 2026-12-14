import ctypes
import os
import sys

ARENAS = 4
_M_ARENA_MAX = -8
OPT_OUT = "TISSUETIE_NO_MALLOC_TUNE"
_done = False


def tune() -> bool:
    """For the command line only: on Linux with glibc, limits the process to ARENAS malloc arenas, so the threaded window reads do
    not each keep their own freed memory resident. A library caller never reaches it. Set TISSUETIE_NO_MALLOC_TUNE to keep the
    process's own setting. Returns whether it was applied."""
    global _done
    if _done or not sys.platform.startswith("linux") or os.environ.get(OPT_OUT) or os.environ.get("MALLOC_ARENA_MAX"):
        return False
    try:
        ok = ctypes.CDLL("libc.so.6").mallopt(_M_ARENA_MAX, ARENAS) == 1
    except (OSError, AttributeError):
        return False
    _done = ok
    return ok
