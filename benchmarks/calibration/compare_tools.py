"""TissueTie and histoalign on the same Xenium sections, back to back on one node, wall time and the peak resident size of the process group
for each. `compare_tools.py --out OUT --env TT_VENV HA_VENV SECTION...`; a SECTION is `crc_P1` or the name of a folder under the comparator
work area `xen`. The two files a section reads are read once first so every run sees a warm cache; each pass runs tissuetie, histoalign and (with --untuned) tissuetie without the arena limit, and the order of the first two alternates between passes; results are
written to OUT/compare.tsv; --untuned adds a third run of tissuetie without the command line's arena limit."""
import argparse
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

TT = Path("<work>")
CRC = Path("<benchmark_archive>/sets/crc_P1")
PRE = "Xenium_V1_Human_Colon_Cancer_P1_CRC_Add_on_FFPE"


def group_rss_mb(pgid: int) -> float:
    total = 0
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            stat = Path(f"/proc/{entry}/stat").read_text().rsplit(")", 1)[1].split()
            if int(stat[3]) == pgid:
                total += int(stat[21]) * os.sysconf("SC_PAGE_SIZE")
        except (OSError, IndexError, ValueError):
            continue
    return total / (1 << 20)


def spec(name: str) -> dict:
    if name == "crc_P1":
        return dict(xenium=str(CRC), he=str(CRC / f"{PRE}_he_image.ome.tif"), morph=str(CRC / "morphology_focus_0000.ome.tif"),
                    he_um=0.2737768, xe_um=0.2125)
    nat = json.load(open(TT / "comparators/work/xen" / name / "inputs.json"))["native"]
    return dict(xenium=nat["xenium_dir"], he=nat["he_native"], morph=nat["dapi_native"], he_um=nat["he_native_um_per_px"],
                xe_um=nat["dapi_native_um_per_px"])


def warm(path: str) -> None:
    with open(path, "rb") as f:
        while f.read(1 << 24):
            pass


def stage(s: dict, folder: Path) -> Path:
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "morphology_focus").mkdir(parents=True)
    for f in ("nucleus_boundaries.parquet", "cells.parquet", "experiment.xenium"):
        os.symlink(Path(s["xenium"]) / f, folder / f)
    os.symlink(s["morph"], folder / "morphology_focus/morphology_focus_0000.ome.tif")
    return folder


def timed(cmd: list[str], env: dict) -> tuple[float, float, int]:
    started = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, env=env)
    peak, stop = [0.0], threading.Event()

    def watch():
        while not stop.is_set():
            peak[0] = max(peak[0], group_rss_mb(proc.pid))
            stop.wait(0.5)

    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    code = proc.wait()
    stop.set()
    thread.join()
    return time.perf_counter() - started, peak[0], code


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--env", nargs=2, required=True, metavar=("TT_VENV", "HA_VENV"))
    ap.add_argument("--untuned", action="store_true", help="also run tissuetie with the arena limit turned off")
    ap.add_argument("--passes", type=int, default=2)
    ap.add_argument("sections", nargs="+")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, OMP_NUM_THREADS="8", OPENBLAS_NUM_THREADS="8", MKL_NUM_THREADS="8")
    tsv = out / "compare.tsv"
    tsv.write_text("section\ttool\tpass\tposition\twall_s\ttree_peak_mb\texit\n")
    for name in a.sections:
        s = spec(name)
        warm(s["he"])
        warm(s["morph"])
        for rnd in range(a.passes):
            order = ["tissuetie", "histoalign"] if rnd % 2 == 0 else ["histoalign", "tissuetie"]
            if a.untuned:
                order.insert(1 + rnd % 2, "tissuetie_untuned")
            run_order(a, out, tsv, name, s, env, rnd, order)
    return 0


def run_order(a, out: Path, tsv: Path, name: str, s: dict, env: dict, rnd: int, order: list[str]) -> None:
    for pos, tool in enumerate(order):
        work = out / name / tool
        shutil.rmtree(work / "project", ignore_errors=True)
        xen = stage(s, work / "xenium_in")
        if tool.startswith("tissuetie"):
            cmd = [f"{a.env[0]}/bin/tissuetie", "--threads", "8", "align", str(xen), "--image", s["he"], "--um-per-px", str(s["he_um"]),
                   "--out", str(work / "project"), "--section", name, "--reference", str(xen / "morphology_focus/morphology_focus_0000.ome.tif"),
                   "--reference-um-per-px", str(s["xe_um"]), "--no-overlay"]
        else:
            cmd = [f"{a.env[1]}/bin/histoalign", "register", "--xenium", str(xen), "--he", s["he"], "--he-mpp", str(s["he_um"]),
                   "--out", str(work / "ha_out"), "--threads", "8"]
        wall, peak, code = timed(cmd, dict(env, TISSUETIE_NO_MALLOC_TUNE="1") if tool == "tissuetie_untuned" else env)
        with open(tsv, "a") as f:
            f.write(f"{name}\t{tool}\t{rnd + 1}\t{pos + 1}\t{wall:.1f}\t{peak:.0f}\t{code}\n")
        shutil.rmtree(work / "xenium_in", ignore_errors=True)
        shutil.rmtree(work / "ha_out", ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
