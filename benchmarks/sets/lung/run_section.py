import argparse
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = Path("<work>/lung_proof")
SAMPLE = 20000
SEED = 0
SAME_MIN_UM = 5.0
SAME_FACTOR = 2.0
SKIP_KEYS = ("audit", "history", "window_map", "limits", "support")


def load_row(table: Path, key: str) -> dict:
    df = pd.read_csv(table, sep="\t", dtype=str, keep_default_na=False)
    dataset, _, section = key.partition("/")
    hit = df[(df.set == dataset) & (df.section == section)]
    if len(hit) != 1:
        raise SystemExit(f"{key}: {len(hit)} rows in {table}")
    return hit.iloc[0].to_dict()


def active(entry: dict, drop: set) -> bool:
    return entry["role"] not in drop


def unzip(entry: dict, user_gunzip: bool) -> bool:
    return bool(entry.get("gunzip") or (user_gunzip and entry.get("gunzip_if_needed")))


def out_name(entry: dict, member: str, rename: bool, user_gunzip: bool = False) -> str:
    base = os.path.basename(member)
    if rename and entry.get("as"):
        return entry["as"]
    if unzip(entry, user_gunzip) and base.endswith(".gz"):
        return base[:-3]
    return base


def copy_stream(src, dest: Path, gunzip: bool) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(dest, "wb") as out:
        stream = gzip.GzipFile(fileobj=src) if gunzip else src
        while True:
            block = stream.read(1 << 22)
            if not block:
                break
            out.write(block)
            n += len(block)
    return n


def extract(entries: list, scratch: Path, rename: bool, user_gunzip: bool = False) -> list:
    done = []
    by_archive = {}
    for e in entries:
        by_archive.setdefault(e["archive"], []).append(e)
    for archive, group in by_archive.items():
        if group[0].get("link"):
            for e in group:
                dest = scratch / e["dest"] / os.path.basename(archive)
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists() or dest.is_symlink():
                    dest.unlink()
                os.symlink(archive, dest)
                done.append({"archive": archive, "member": "(linked, read in place)", "dest": str(dest.relative_to(scratch)), "bytes": 0})
            continue
        if not group[0]["pattern"]:
            for e in group:
                dest = scratch / e["dest"] / out_name(e, archive, rename, user_gunzip)
                with open(archive, "rb") as src:
                    n = copy_stream(src, dest, unzip(e, user_gunzip))
                done.append({"archive": archive, "member": "(whole file)", "dest": str(dest.relative_to(scratch)), "bytes": n})
            continue
        rx = [(re.compile(e["pattern"]), e) for e in group]
        counts = [0] * len(rx)
        wanted = [e.get("count") for e in group]
        stop_early = all(w for w in wanted)
        if archive.endswith(".zip"):
            with zipfile.ZipFile(archive) as z:
                for info in z.infolist():
                    if info.is_dir():
                        continue
                    for i, (r, e) in enumerate(rx):
                        if r.search(info.filename):
                            dest = scratch / e["dest"] / out_name(e, info.filename, rename, user_gunzip)
                            with z.open(info) as src:
                                n = copy_stream(src, dest, unzip(e, user_gunzip))
                            done.append({"archive": archive, "member": info.filename, "dest": str(dest.relative_to(scratch)), "bytes": n})
                            counts[i] += 1
        else:
            with tarfile.open(archive, "r|gz") as t:
                for m in t:
                    if not m.isfile():
                        continue
                    for i, (r, e) in enumerate(rx):
                        if r.search(m.name):
                            dest = scratch / e["dest"] / out_name(e, m.name, rename, user_gunzip)
                            n = copy_stream(t.extractfile(m), dest, unzip(e, user_gunzip))
                            done.append({"archive": archive, "member": m.name, "dest": str(dest.relative_to(scratch)), "bytes": n})
                            counts[i] += 1
                    if stop_early and all(c >= w for c, w in zip(counts, wanted)):
                        break
        missing = [e["pattern"] for c, e in zip(counts, group) if c == 0]
        if missing:
            raise SystemExit(f"nothing in {archive} matched {missing}")
    return done


def sthelar_table(zip_path: Path, dest: Path) -> int:
    import zarr
    from zarr.storage import ZipStore

    store = ZipStore(str(zip_path), mode="r")
    root = zarr.open_group(store, mode="r", path=zip_path.name[:-4], zarr_format=2)
    xy = np.asarray(root["tables/table_cells/obsm/spatial"][:], float)
    store.close()
    dest.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"x": xy[:, 0], "y": xy[:, 1]}).to_csv(dest, index=False)
    return len(xy)


def arguments(row: dict, drop: set, rename: bool, extra: str, mol_override: str = "") -> tuple[list, list]:
    mol = mol_override or row["molecular_arg"]
    ref = row["reference_arg"]
    ali = row["alignment_arg"]
    entries = json.loads(row["extract"])
    if rename:
        renamed = [e for e in entries if e.get("as") and e["role"] == "molecular"]
        if renamed:
            mol = f"{renamed[0]['dest']}" if row["platform"] in ("visium", "visium_hd") else f"{renamed[0]['dest']}/{renamed[0]['as']}"
        if any(e.get("as") and e["role"] == "reference" for e in entries):
            ref = ""
    if "reference" in drop:
        ref = ""
    if "alignment" in drop:
        ali = ""
    mol = mol if mol.startswith("/") else f"$SCRATCH/{mol}"
    common = []
    if ref:
        common += ["--reference", f"$SCRATCH/{ref}"]
    if "pairing" not in drop and (row["pairing"] == "serial_section" or row["platform"] in ("visium", "visium_hd")):
        common += ["--pairing", row["pairing"]]
    common += extra.split()
    align = [mol, "--image", row["image"], "--out", "$OUT", "--section", row["section"]] + common
    if ali:
        align += ["--alignment", f"$SCRATCH/{ali}"]
    check = ["--molecular", mol, "--image", row["image"], "--section", row["section"]] + common
    return align, check


def fill(args: list, scratch: Path, out: Path) -> list:
    return [a.replace("$SCRATCH", str(scratch)).replace("$OUT", str(out)) for a in args]


def tool_command() -> str:
    found = shutil.which("tissuetie")
    if not found:
        raise SystemExit("tissuetie is not on PATH: activate <work>/venvs/tt_pkg")
    return found


def run(cmd: list, log: Path) -> dict:
    started = time.perf_counter()
    with open(log.with_suffix(".out"), "wb") as so, open(log.with_suffix(".err"), "wb") as se:
        proc = subprocess.Popen(cmd, stdout=so, stderr=se)
        _, status, usage = os.wait4(proc.pid, 0)
    wall = time.perf_counter() - started
    code = os.waitstatus_to_exitcode(status)
    return {"exit_status": code, "wall_s": round(wall, 1), "peak_rss_mb": round(usage.ru_maxrss / 1024, 1),
            "stdout": log.with_suffix(".out").read_text(errors="replace"), "stderr": log.with_suffix(".err").read_text(errors="replace")}


def flat(obj, prefix=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in SKIP_KEYS:
                continue
            yield from flat(v, f"{prefix}{k}.")
    elif isinstance(obj, bool):
        return
    elif isinstance(obj, (int, float)):
        yield prefix[:-1], obj


def error_numbers(folder: Path) -> dict:
    out = {}
    for name in ("transform.json", "measurement.json"):
        path = folder / name
        if path.is_file():
            doc = json.loads(path.read_text())
            for k, v in flat(doc):
                if any(w in k for w in ("um", "residual", "p90", "p50", "median", "error", "offset", "shift", "inlier", "ratio", "share")):
                    out[f"{name.split('.')[0]}.{k}"] = v
    return out


def decompose(L: np.ndarray) -> dict:
    det = float(np.linalg.det(L))
    mirror = det < 0
    M = L @ np.diag([-1.0, 1.0]) if mirror else L
    rot = float(np.degrees(np.arctan2(M[1, 0] - M[0, 1], M[0, 0] + M[1, 1])))
    return {"scale": float(np.sqrt(abs(det))), "rotation_deg": rot, "mirror": bool(mirror)}


def wrap(deg: float) -> float:
    return float((deg + 180.0) % 360.0 - 180.0)


def sample(xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if len(xy) <= SAMPLE:
        idx = np.arange(len(xy))
    else:
        idx = np.sort(np.random.default_rng(SEED).choice(len(xy), SAMPLE, replace=False))
    return xy[idx], idx


def handmade_um(row: dict, handmade: dict, mol, he_um: float) -> tuple[np.ndarray, np.ndarray]:
    M = np.asarray(handmade["matrix_3x3"], float)
    u = float(mol.layer_um_per_px or 1.0)
    L = he_um * M[:2, :2] / u
    t = he_um * M[:2, 2]
    return L, t


def overlay(row: dict, tool_um: np.ndarray, hand_um: np.ndarray, he_um: float, path: Path, note: str) -> dict:
    import cv2
    import tifffile

    with tifffile.TiffFile(row["image"]) as tif:
        levels = tif.series[0].levels
        w0 = levels[0].shape[1]
        pick = 0
        for i, lv in enumerate(levels):
            pick = i
            if max(lv.shape[:2]) <= 2200:
                break
        img = levels[pick].asarray()
    img = np.ascontiguousarray(img[..., :3]) if img.ndim == 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)
    f = img.shape[1] / w0 / he_um
    rng = np.random.default_rng(SEED)
    n = min(len(tool_um), 2500)
    idx = rng.choice(len(tool_um), n, replace=False) if len(tool_um) > n else np.arange(len(tool_um))
    for p in hand_um[idx]:
        cv2.circle(img, (int(round(p[0] * f)), int(round(p[1] * f))), 4, (255, 140, 0), 1, cv2.LINE_AA)
    for p in tool_um[idx]:
        cv2.circle(img, (int(round(p[0] * f)), int(round(p[1] * f))), 2, (0, 220, 255), -1, cv2.LINE_AA)
    bar = np.full((34, img.shape[1], 3), 255, np.uint8)
    cv2.putText(bar, note, (6, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (20, 20, 20), 1, cv2.LINE_AA)
    img = np.vstack([bar, img])
    quality = 85
    while True:
        ok, buf = cv2.imencode(".jpg", cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, quality])
        if len(buf) < 1_800_000 or quality <= 40:
            break
        quality -= 10
        if quality < 60:
            img = cv2.resize(img, None, fx=0.75, fy=0.75, interpolation=cv2.INTER_AREA)
    path.write_bytes(buf.tobytes())
    return {"file": path.name, "bytes": len(buf), "level": pick, "points_drawn": int(n)}


def verdict_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def tier_of(line: str) -> str | None:
    m = re.match(r"^[^:]+: (nucleus_verified|tissue_verified|region_level|pending|proposed_unverified)\b", line)
    return m.group(1) if m else None


def pick(doc: dict, *names):
    for name in names:
        node = doc
        for part in name.split("."):
            node = node.get(part) if isinstance(node, dict) else None
        if node is not None:
            return node
    return None


def record_summary(folder: Path) -> dict:
    out = {}
    tf, ms = folder / "transform.json", folder / "measurement.json"
    t = json.loads(tf.read_text()) if tf.is_file() else {}
    m = json.loads(ms.read_text()) if ms.is_file() else {}
    out["tier"] = t.get("tier") or m.get("tier")
    out["status"] = t.get("status") or m.get("status")
    out["residual_um"] = t.get("residual_um")
    out["proposer"] = t.get("proposer") or m.get("proposer")
    out["kept"] = pick(m, "search.kept", "kept")
    out["proposed_unverified"] = pick(m, "proposed_unverified", "search.proposed_unverified", "measurement.proposed_unverified")
    out["route"] = pick(m, "measurement.route")
    out["covered_share"] = pick(m, "measurement.covered_share", "covered_share", "keypoints.kept.covered_share")
    ps = pick(m, "measurement.passed_share")
    out["passed_share"] = ps if ps is not None else pick(m, "keypoints.kept.passed_share")
    out["n_windows"] = pick(m, "measurement.n_windows")
    out["n_measurable"] = pick(m, "measurement.n_measurable")
    out["n_measured"] = pick(m, "measurement.n_measured", "n_measured")
    out["n_inconclusive"] = pick(m, "measurement.n_inconclusive", "n_inconclusive")
    out["n_ambiguous"] = pick(m, "measurement.n_ambiguous")
    out["neighbour_test"] = pick(m, "measurement.neighbour_test")
    out["registration_error_um"] = pick(m, "measurement.registration_error_um")
    out["needs"] = pick(m, "measurement.needs")
    out["reason"] = pick(m, "measurement.reason", "reason", "keypoints.kept.reason")
    out["reasons"] = t.get("reasons")
    out["needs_review"] = t.get("needs_review") if "needs_review" in t else m.get("needs_review")
    out["flags"] = pick(m, "measurement.flags")
    out["notes"] = m.get("notes")
    return out


def provenance() -> dict:
    p = ROOT / f"wheel_{os.environ.get('TT_COMMIT', '')}" / "PROVENANCE.txt"
    out = {}
    if p.is_file():
        for line in p.read_text().splitlines():
            k, _, v = line.partition("=")
            out[k.strip()] = v.strip()
    return out


TIER_RANK = {"nucleus_verified": 0, "tissue_verified": 1, "region_level": 2, "pending": 3}


def best_candidate(folder: Path, xy: np.ndarray, hand: np.ndarray) -> dict | None:
    from tissuetie.transforms import apply_transform

    path = folder / "measurement.json"
    if not path.is_file():
        return None
    doc = json.loads(path.read_text())
    raw = doc.get("search", {}).get("candidates") or doc.get("candidates") or []
    cands = [dict(c, candidate=c.get("candidate") or c.get("name")) for c in raw if c.get("transform", {}).get("matrix")]
    if not cands:
        return None
    best = min(cands, key=lambda c: (TIER_RANK.get(c.get("tier"), 4), c.get("residual_p90_um") if c.get("residual_p90_um") is not None else 1e9))
    pts = np.asarray(apply_transform(best["transform"], xy), float)
    d = np.hypot(*(pts - hand).T)
    return {"candidate": best["candidate"], "tier": best.get("tier"), "residual_p90_um": best.get("residual_p90_um"),
            "distance_median_um": round(float(np.median(d)), 3), "distance_p90_um": round(float(np.percentile(d, 90)), 3),
            "distance_max_um": round(float(d.max()), 3), "n_candidates": len(cands)}


def compare(row, doc, handmade, mol, he_um, folder=None) -> tuple[dict, np.ndarray, np.ndarray]:
    from tissuetie.project import record_from_doc
    from tissuetie.transforms import apply_transform

    xy, idx = sample(mol.xy)
    rec = record_from_doc(doc)
    tool = np.asarray(apply_transform(rec, xy), float)
    L, t = handmade_um(row, handmade, mol, he_um)
    hand = xy @ L.T + t
    d = np.hypot(*(tool - hand).T)
    tool_base = np.asarray(rec.get("base_matrix") if rec.get("warp") else rec["matrix"], float)[:2, :2]
    dt, dh = decompose(tool_base), decompose(L)
    stated = float(row["handmade_residual_um"]) if row["handmade_residual_um"] else None
    limit = max(SAME_MIN_UM, SAME_FACTOR * (stated or 0.0))
    p90 = float(np.percentile(d, 90))
    out = {"n_points": int(len(xy)), "n_points_total": int(len(mol.xy)), "sample_seed": SEED,
           "distance_median_um": round(float(np.median(d)), 3), "distance_p90_um": round(p90, 3), "distance_max_um": round(float(d.max()), 3),
           "tool_rotation_deg": round(dt["rotation_deg"], 4), "handmade_rotation_deg": round(dh["rotation_deg"], 4),
           "rotation_difference_deg": round(wrap(dt["rotation_deg"] - dh["rotation_deg"]), 4),
           "tool_scale": round(dt["scale"], 6), "handmade_scale": round(dh["scale"], 6),
           "scale_ratio_tool_over_handmade": round(dt["scale"] / dh["scale"], 6),
           "tool_mirror": dt["mirror"], "handmade_mirror": dh["mirror"], "mirror_agrees": dt["mirror"] == dh["mirror"],
           "tool_transform_is_warp": bool(doc.get("warp")), "handmade_stated_residual_um": stated,
           "same_placement_limit_um": round(limit, 3), "same_placement": bool(p90 <= limit and dt["mirror"] == dh["mirror"])}
    if folder is not None:
        out["best_candidate_in_search"] = best_candidate(folder, xy, hand)
    return out, tool, hand


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("row", help="SET/SECTION")
    ap.add_argument("--table", default=str(HERE / "sections.tsv"))
    ap.add_argument("--variant", default="main")
    ap.add_argument("--drop", default="", help="comma list of reference, alignment, pairing")
    ap.add_argument("--rename", action="store_true", help="a user's workaround: give GEO files their Space Ranger names")
    ap.add_argument("--gunzip", action="store_true", help="a user's workaround: gunzip the small files marked gunzip_if_needed (scale factors)")
    ap.add_argument("--extra", default="", help="extra flags for align and check, recorded in the result")
    ap.add_argument("--prep", default="", choices=("", "sthelar_table"), help="a user's workaround step run before align")
    ap.add_argument("--scratch-root", default=str(ROOT / "scratch"))
    ap.add_argument("--results-root", default=str(ROOT / "results"))
    ap.add_argument("--keep-scratch", action="store_true")
    a = ap.parse_args()
    row = load_row(Path(a.table), a.row)
    drop = {d for d in a.drop.split(",") if d}
    safe = f"{row['set']}__{row['section']}__{a.variant}"
    scratch = Path(a.scratch_root) / safe
    results = Path(a.results_root) / row["set"] / row["section"] / a.variant
    if scratch.exists():
        shutil.rmtree(scratch)
    if results.exists():
        shutil.rmtree(results)
    scratch.mkdir(parents=True)
    results.mkdir(parents=True)
    if not row["image"]:
        (results / "result.json").write_text(json.dumps({
            "row": a.row, "variant": a.variant, "set": row["set"], "section": row["section"], "platform": row["platform"], "pairing": row["pairing"],
            "case": row["case"], "expected": row["expected"], "handmade_tier": row["handmade_tier"], "handmade_residual_um": row["handmade_residual_um"],
            "handmade_residual_basis": row["handmade_residual_basis"], "dropped": [], "rename_workaround": False, "extra_flags": "", "package": provenance(),
            "prepare": {"wall_s": 0.0}, "align": {"exit_status": None, "verdict": "not run: no slide image is registered for this section, so there is nothing to give --image",
                                                  "wall_s": None, "peak_rss_mb": None, "stdout": "", "stderr": ""}}, indent=1))
        shutil.rmtree(scratch, ignore_errors=True)
        print(json.dumps({"row": a.row, "not_run": "no image registered"}))
        return 0
    out = results / "project"
    result = {"row": a.row, "variant": a.variant, "prep_workaround": a.prep, "dropped": sorted(drop), "rename_workaround": a.rename, "gunzip_workaround": a.gunzip, "extra_flags": a.extra,
              "set": row["set"], "section": row["section"], "platform": row["platform"], "pairing": row["pairing"], "case": row["case"],
              "expected": row["expected"], "handmade_tier": row["handmade_tier"], "handmade_residual_um": row["handmade_residual_um"],
              "handmade_residual_basis": row["handmade_residual_basis"], "package": provenance(), "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    entries = [e for e in json.loads(row["extract"]) if active(e, drop)]
    t0 = time.perf_counter()
    prep = extract(entries, scratch, a.rename, a.gunzip)
    result["prepare"] = {"wall_s": round(time.perf_counter() - t0, 1), "files": prep, "scratch_bytes": sum(p.stat().st_size for p in scratch.rglob("*") if p.is_file() and not p.is_symlink())}
    override = ""
    if a.prep == "sthelar_table":
        n_cells = sthelar_table(scratch / "files" / os.path.basename(row["molecular_arg"]), scratch / "table" / "cells.csv")
        override = "table/cells.csv"
        result["prepare"]["workaround_cells_written"] = n_cells
    align_args, check_args = arguments(row, drop, a.rename, a.extra, override)
    align_cmd = [tool_command(), "align"] + fill(align_args, scratch, out)
    result["align_command"] = "tissuetie align " + " ".join(align_args)
    if not drop and not a.rename and not a.extra and not a.prep:
        planned = row["align_command"].split(" ", 2)[2]
        built = " ".join(align_args)
        if planned != built:
            raise SystemExit(f"command drift:\n{planned}\n{built}")
    r = run(align_cmd, results / "align")
    line = verdict_line(r["stdout"])
    result["align"] = {"exit_status": r["exit_status"], "wall_s": r["wall_s"], "peak_rss_mb": r["peak_rss_mb"], "verdict": line,
                       "tier": tier_of(line), "stdout": r["stdout"].strip()[:3000], "stderr": r["stderr"].strip()[-3000:]}
    folder = out / "sections" / row["section"] / "layer"
    doc = json.loads((folder / "transform.json").read_text()) if (folder / "transform.json").is_file() else None
    if doc:
        result["align"]["errors"] = error_numbers(folder)
        result["record"] = record_summary(folder)
        result["align"]["proposer"] = doc.get("proposer")
        result["align"]["status"] = doc.get("status")
        result["align"]["reasons"] = [x["code"] for x in doc.get("reasons", [])]
    handmade = None
    if row["handmade_archive"]:
        handmade = json.loads(Path(row["handmade_archive"]).read_text())
    mol = he_um = None
    if handmade is not None:
        try:
            from tissuetie.inputs import read_molecular
            from tissuetie.workflow import image_pixel_size

            filled = fill(check_args, scratch, out)
            mol_arg = filled[1]
            flags = {filled[i]: filled[i + 1] for i in range(2, len(filled) - 1) if filled[i].startswith("--")}
            kw = {}
            for flag, name, cast in (("--reference", "reference_image", str), ("--pairing", "pairing", str), ("--platform", "platform", str),
                                     ("--unit", "unit", str), ("--reference-um-per-px", "reference_um_per_px", float),
                                     ("--reference-kind", "reference_kind", str), ("--scalefactors", "scalefactors_file", str),
                                     ("--table", "table_name", str), ("--coordinate-um-per-px", "coordinate_um_per_px", float)):
                if flag in flags:
                    kw[name] = cast(flags[flag])
            declared = float(flags["--um-per-px"]) if "--um-per-px" in flags else None
            mol = read_molecular(mol_arg, **kw)
            he_um, _, _ = image_pixel_size(Path(row["image"]), declared)
        except Exception as exc:
            result["handmade_read_error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:400]}"
    if mol is not None and he_um is not None:
        L, t = handmade_um(row, handmade, mol, he_um)
        six = ",".join(repr(float(v)) for v in (L[0, 0], L[0, 1], t[0], L[1, 0], L[1, 1], t[1]))
        check_cmd = [tool_command(), "check"] + fill(check_args, scratch, out) + ["--", six]
        c = run(check_cmd, results / "check")
        cline = verdict_line(c["stdout"])
        result["check"] = {"command": "tissuetie check " + " ".join(check_args) + " -- " + six, "exit_status": c["exit_status"], "wall_s": c["wall_s"],
                           "peak_rss_mb": c["peak_rss_mb"], "verdict": cline, "tier": tier_of(cline), "stdout": c["stdout"].strip()[:2000],
                           "stderr": c["stderr"].strip()[-2000:]}
        result["pixel_size_um_read_from_image"] = he_um
        result["layer_um_per_px"] = mol.layer_um_per_px
        if doc:
            try:
                cmp, tool_pts, hand_pts = compare(row, doc, handmade, mol, he_um, folder)
                result["comparison"] = cmp
                note = f"cyan: TissueTie placement, orange rings: hand-made placement; p90 distance {cmp['distance_p90_um']} um; {row['set']} {row['section']}"
                result["overlay"] = overlay(row, tool_pts, hand_pts, he_um, results / "overlay.jpg", note)
            except Exception as exc:
                result["comparison_error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:400]}"
    result["wall_s_total"] = round(time.perf_counter() - t0, 1)
    result["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    (results / "result.json").write_text(json.dumps(result, indent=1, default=str))
    if not a.keep_scratch:
        shutil.rmtree(scratch, ignore_errors=True)
    print(json.dumps({k: result.get(k) for k in ("row", "variant")} | {"verdict": result["align"]["verdict"], "exit": result["align"]["exit_status"],
                                                                     "p90": (result.get("comparison") or {}).get("distance_p90_um")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
