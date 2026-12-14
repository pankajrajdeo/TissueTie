"""Where the memory of `align` goes on a Visium HD bin layer: the same trace as `crc_memtrace.py` (tracemalloc, the stage active, the peak
of each stage in `stage_memory.tsv`, the largest allocations still held in `trace.txt`), on the comparator's prepared input `inputs.json` of a
Visium HD set with the layer as the array-grid bin positions and, with --reference, the counts image."""
import argparse
import contextlib
import json
import os
import shutil
import sys
import threading
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from crc_reads import tree_rss_mb  # noqa: E402

STEP_MB = 250.0
SAMPLE_S = 0.1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--threads", default="8")
    ap.add_argument("--frames", type=int, default=5)
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--start", choices=("A", "B"), default="A")
    ap.add_argument("--reference", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    shutil.rmtree(out, ignore_errors=True)
    inp = json.loads(Path(a.inputs).read_text())
    hd = inp["hd"]
    mpp, bin_um = float(hd["microns_per_pixel"]), float(hd["bin_um"])
    import pandas as pd

    src = Path(hd["binned"]) / "square_008um" / "spatial"
    stage = out / "hd_in"
    sdir = stage / "binned_outputs" / "square_008um" / "spatial"
    sdir.mkdir(parents=True)
    df = pd.read_parquet(src / "tissue_positions.parquet")
    df["pxl_col_in_fullres"] = (df["array_col"].to_numpy(float) + 0.5) * bin_um / mpp
    df["pxl_row_in_fullres"] = (df["array_row"].to_numpy(float) + 0.5) * bin_um / mpp
    df.to_parquet(sdir / "tissue_positions.parquet")
    shutil.copy(src / "scalefactors_json.json", sdir / "scalefactors_json.json")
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
    cmd = ["--threads", a.threads, "align", str(stage), "--image", hd["he_btf"], "--um-per-px", str(mpp), "--bin-size", str(int(bin_um)),
           "--out", str(out / "project"), "--section", inp["id"], "--no-overlay"]
    if a.reference:
        cmd += ["--reference", inp["mol"], "--reference-um-per-px", str(inp["mol_px_um"][0]), "--reference-kind", "fluorescence"]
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
