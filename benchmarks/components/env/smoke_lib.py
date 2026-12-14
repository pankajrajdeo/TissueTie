import json
import sys
import time
import traceback

import numpy as np


def random_image(seed=0, size=512):
    return np.random.default_rng(seed).integers(0, 256, (size, size, 3), dtype=np.uint8)


def random_pair(size=512):
    base = random_image(0, size + 32)
    return base[:size, :size].copy(), base[16:16 + size, 16:16 + size].copy()


def cuda_sync_reset():
    import torch

    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()


def run(name, fn, framework="torch"):
    record = {"item": name, "imports": True, "cuda": False, "seconds": None, "peak_gpu_mb": None, "error": None}
    try:
        if framework == "torch":
            import torch

            record["cuda"] = bool(torch.cuda.is_available())
            torch.cuda.reset_peak_memory_stats()
        elif framework == "tf":
            import tensorflow as tf

            record["cuda"] = bool(tf.config.list_physical_devices("GPU"))
            tf.config.experimental.reset_memory_stats("GPU:0")
        t0 = time.time()
        extra = fn()
        if framework == "torch":
            torch.cuda.synchronize()
            record["peak_gpu_mb"] = round(torch.cuda.max_memory_allocated() / 2**20, 1)
        elif framework == "tf":
            record["peak_gpu_mb"] = round(tf.config.experimental.get_memory_info("GPU:0")["peak"] / 2**20, 1)
        record["seconds"] = round(time.time() - t0, 2)
        if extra:
            record["detail"] = extra
    except BaseException as exc:
        record["error"] = "%s: %s" % (type(exc).__name__, str(exc)[:400])
        traceback.print_exc(file=sys.stderr)
    print("SMOKE " + json.dumps(record), flush=True)
    return record
