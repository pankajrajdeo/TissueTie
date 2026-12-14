"""Where the time and the memory go on the development pair crc_P1: every H&E nucleus read and detection (x0, y0, margin, detector)
is logged as `align` runs, the area read is set against the union of that area, and the memory of the whole process tree is
sampled while each stage is active. Only crc_P1 is used. Same command line as `crc_development.py`; the log is `reads.tsv`,
`stage_memory.tsv` and `reads_summary.json` in OUT."""
import argparse
import contextlib
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from crc_development import D, HE_UM, PRE, XE_UM  # noqa: E402

SAMPLE_S = 0.2


def tree_rss_mb() -> float:
    parent, rss = {}, {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        with contextlib.suppress(Exception):
            stat = Path(f"/proc/{entry}/stat").read_text().rsplit(")", 1)[1].split()
            parent[int(entry)] = int(stat[1])
            rss[int(entry)] = int(stat[21]) * os.sysconf("SC_PAGE_SIZE")
    mine, grew = {os.getpid()}, True
    while grew:
        grew = False
        for pid, ppid in parent.items():
            if ppid in mine and pid not in mine:
                mine.add(pid)
                grew = True
    return sum(rss.get(p, 0) for p in mine) / (1 << 20)


def union_area(boxes: list, step: float = 8.0) -> float:
    if not boxes:
        return 0.0
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    w = int(np.ceil((max(b[2] for b in boxes) - x0) / step)) + 1
    h = int(np.ceil((max(b[3] for b in boxes) - y0) / step)) + 1
    m = np.zeros((h, w), bool)
    for bx0, by0, bx1, by1 in boxes:
        m[int((by0 - y0) // step):int(np.ceil((by1 - y0) / step)), int((bx0 - x0) // step):int(np.ceil((bx1 - x0) / step))] = True
    return float(m.sum()) * step * step


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--threads", default="8")
    a = ap.parse_args()
    out = Path(a.out)
    shutil.rmtree(out, ignore_errors=True)
    stage = out / "bundle"
    (stage / "morphology_focus").mkdir(parents=True)
    for f, dst in (("nucleus_boundaries.parquet",) * 2, ("cells.parquet",) * 2, ("experiment.xenium",) * 2,
                   ("morphology_focus_0000.ome.tif", "morphology_focus/morphology_focus_0000.ome.tif")):
        os.symlink(D / f, stage / dst)

    from tissuetie import cost
    from tissuetie.propose import nucleus_density as nd
    from tissuetie.cli import main as cli

    reads, active, memory = [], [], {}
    lock = threading.Lock()
    stop = threading.Event()
    stages = {}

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

    def sampler():
        while not stop.is_set():
            rss = tree_rss_mb()
            with lock:
                for n in set(active) or {"(none)"}:
                    memory[n] = max(memory.get(n, 0.0), rss)
            time.sleep(SAMPLE_S)

    for name in ("_he_nuclei", "_he_nuclei_multiscale"):
        original = getattr(nd, name)
        cache_name = name

        def wrapped(pyr, x0, y0, margin, _orig=original, _name=name):
            key = (round(x0, 3), round(y0, 3), margin)
            if key not in pyr.__dict__.get(_name, {}):
                reads.append({"detector": "multiscale" if "multi" in _name else "single", "x0": x0, "y0": y0, "margin": margin,
                              "box": (x0 - margin, y0 - margin, x0 + nd.WINDOW_UM + margin, y0 + nd.WINDOW_UM + margin),
                              "t": time.time()})
            return _orig(pyr, x0, y0, margin)

        setattr(nd, name, wrapped)
        import tissuetie.align as al

        if hasattr(al, name):
            setattr(al, name, wrapped)

    cmd = ["--threads", a.threads, "align", str(stage), "--image", str(D / f"{PRE}_he_image.ome.tif"), "--um-per-px", str(HE_UM),
           "--out", str(out / "project"), "--section", "crc_P1", "--no-overlay",
           "--reference", str(stage / "morphology_focus/morphology_focus_0000.ome.tif"), "--reference-um-per-px", str(XE_UM)]
    th = threading.Thread(target=sampler, daemon=True)
    th.start()
    t0 = time.time()
    code = cli(cmd)
    wall = time.time() - t0
    stop.set()
    th.join()
    rows = pd.DataFrame([{k: v for k, v in r.items() if k != "box"} for r in reads])
    rows.to_csv(out / "reads.tsv", sep="\t", index=False)
    summary = {"exit": code, "wall_s": round(wall, 1), "reads": len(reads)}
    for det in ("single", "multiscale", None):
        boxes = [r["box"] for r in reads if det is None or r["detector"] == det]
        total = sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes)
        union = union_area(boxes)
        summary[det or "both"] = {"reads": len(boxes), "area_read_mm2": round(total / 1e6, 3), "union_mm2": round(union / 1e6, 3),
                                  "ratio": None if union == 0 else round(total / union, 2)}
    margins = rows.groupby(["detector", "margin"]).size().reset_index(name="n") if len(rows) else rows
    summary["by_margin"] = margins.to_dict(orient="records") if len(rows) else []
    windows = {(round(r["x0"], 3), round(r["y0"], 3)) for r in reads}
    summary["distinct_window_origins"] = len(windows)
    tissue = None
    pd.DataFrame([{"stage": k, "tree_rss_peak_mb": round(v, 1)} for k, v in sorted(memory.items(), key=lambda kv: -kv[1])]).to_csv(
        out / "stage_memory.tsv", sep="\t", index=False)
    summary["stages"] = cost.stages()
    (out / "reads_summary.json").write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps({k: v for k, v in summary.items() if k != "stages"}, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
