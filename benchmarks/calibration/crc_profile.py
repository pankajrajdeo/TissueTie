"""A thread-aware sampling profile (the main thread is prefixed MAIN) of `align` on crc_P1: every 10 ms the stacks of all threads are read, and for the stages named in
STAGES the function at the top of each stack (self) and every function on it (inclusive) are counted, so a call that runs in a
thread pool is seen. Output `profile_<stage>.tsv` in OUT. Only crc_P1 is used."""
import argparse
import collections
import contextlib
import os
import shutil
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from crc_development import D, HE_UM, PRE, XE_UM  # noqa: E402

STAGES = ("first_measure", "select_measures", "report_measure", "polish_measure", "search", "polish", "tissue_mask")
SAMPLE_S = 0.01


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--threads", default="8")
    ap.add_argument("--no-reference", action="store_true")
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

    active, lock = [], threading.Lock()
    self_counts = collections.defaultdict(collections.Counter)
    incl_counts = collections.defaultdict(collections.Counter)
    samples = collections.Counter()
    real_stage = cost.stage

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
    stop = threading.Event()
    me = threading.get_ident()

    def sampler():
        while not stop.is_set():
            with lock:
                names = [n for n in set(active) if n in STAGES]
            if names:
                for tid, frame in sys._current_frames().items():
                    if tid == threading.get_ident():
                        continue
                    stack, f = [], frame
                    while f is not None:
                        stack.append(f"{Path(f.f_code.co_filename).name}:{f.f_code.co_name}")
                        f = f.f_back
                    if tid == me:
                        stack = ["MAIN " + x for x in stack]
                    for n in names:
                        samples[n] += 1
                        self_counts[n][stack[0]] += 1
                        for s in set(stack):
                            incl_counts[n][s] += 1
            time.sleep(SAMPLE_S)

    threading.Thread(target=sampler, daemon=True).start()
    cmd = ["--threads", a.threads, "align", str(stage), "--image", str(D / f"{PRE}_he_image.ome.tif"), "--um-per-px", str(HE_UM),
           "--out", str(out / "project"), "--section", "crc_P1", "--no-overlay"]
    if not a.no_reference:
        cmd += ["--reference", str(stage / "morphology_focus/morphology_focus_0000.ome.tif"), "--reference-um-per-px", str(XE_UM)]
    t0 = time.time()
    code = cli(cmd)
    stop.set()
    for n in STAGES:
        total = max(samples[n], 1)
        lines = ["kind\tfunction\tsamples\tshare_of_thread_samples"]
        for kind, counts in (("self", self_counts[n]), ("inclusive", incl_counts[n])):
            for fn, c in counts.most_common(40):
                lines.append(f"{kind}\t{fn}\t{c}\t{c / total:.3f}")
        (out / f"profile_{n}.tsv").write_text("\n".join(lines))
    print({"exit": code, "wall_s": round(time.time() - t0, 1), "samples": dict(samples)})
    return 0


if __name__ == "__main__":
    sys.exit(main())
