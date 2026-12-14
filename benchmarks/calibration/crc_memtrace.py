"""Where the memory of `align` goes on crc_P1: tracemalloc runs for the whole alignment and, each time the resident size of the process
tree passes its earlier maximum by STEP_MB, the stage that is active, the size and the largest Python and numpy allocations still held
(with the call chain that made them) are written to `trace.txt` in OUT; the peak of each stage is in `stage_memory.tsv`. Only crc_P1 is
used. Same command line as `crc_reads.py`."""
import argparse
import contextlib
import os
import shutil
import sys
import threading
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from crc_development import D, HE_UM, PRE, XE_UM  # noqa: E402
from crc_reads import tree_rss_mb  # noqa: E402

STEP_MB = 250.0
SAMPLE_S = 0.1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--threads", default="8")
    ap.add_argument("--frames", type=int, default=5)
    a = ap.parse_args()
    out = Path(a.out)
    shutil.rmtree(out, ignore_errors=True)
    stage = out / "bundle"
    (stage / "morphology_focus").mkdir(parents=True)
    for f, dst in (("nucleus_boundaries.parquet",) * 2, ("cells.parquet",) * 2, ("experiment.xenium",) * 2,
                   ("morphology_focus_0000.ome.tif", "morphology_focus/morphology_focus_0000.ome.tif")):
        os.symlink(D / f, stage / dst)
    from tissuetie import cost
    from tissuetie.cli import main as cli

    active, memory, lock, stop = [], {}, threading.Lock(), threading.Event()
    real_stage = cost.stage
    trace = open(out / "trace.txt", "w")

    @contextlib.contextmanager
    def stage_ctx(name):
        with lock:
            active.append(name)
        try:
            with real_stage(name):
                yield
        finally:
            with lock:
                active.remove(name)

    cost.stage = stage_ctx

    def sampler():
        high = 0.0
        while not stop.is_set():
            rss = tree_rss_mb()
            with lock:
                names = sorted(set(active)) or ["(none)"]
                for n in names:
                    memory[n] = max(memory.get(n, 0.0), rss)
            if rss > high + STEP_MB:
                high = rss
                current, peak = tracemalloc.get_traced_memory()
                trace.write(f"\n=== rss {rss:.0f} MB, python-traced {current / 1e6:.0f} MB (peak {peak / 1e6:.0f}), stage {names}\n")
                for stat in tracemalloc.take_snapshot().statistics("traceback")[:6]:
                    trace.write(f"  {stat.size / 1e6:.0f} MB in {stat.count} blocks\n")
                    for line in stat.traceback.format()[-a.frames * 2:]:
                        trace.write("    " + line.strip() + "\n")
                trace.flush()
            time.sleep(SAMPLE_S)

    tracemalloc.start(a.frames)
    th = threading.Thread(target=sampler, daemon=True)
    th.start()
    cmd = ["--threads", a.threads, "align", str(stage), "--image", str(D / f"{PRE}_he_image.ome.tif"), "--um-per-px", str(HE_UM),
           "--out", str(out / "project"), "--section", "crc_P1", "--no-overlay",
           "--reference", str(stage / "morphology_focus/morphology_focus_0000.ome.tif"), "--reference-um-per-px", str(XE_UM)]
    t0 = time.time()
    code = cli(cmd)
    stop.set()
    th.join()
    trace.close()
    rows = ["stage\ttree_rss_peak_mb"] + [f"{k}\t{v:.1f}" for k, v in sorted(memory.items(), key=lambda kv: -kv[1])]
    (out / "stage_memory.tsv").write_text("\n".join(rows))
    print({"exit": code, "wall_s": round(time.time() - t0, 1), "peak_mb": max(memory.values(), default=0)})
    return 0


if __name__ == "__main__":
    sys.exit(main())
