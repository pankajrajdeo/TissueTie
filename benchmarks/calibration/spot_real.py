"""Calibration of the spot-route thresholds on real Visium sections whose frame was placed by hand: the hand-made frame is the
known-good case and planted faults are the known-bad cases (the frame shifted by 15 to 150 um, the layer's own points shifted by 30 to 150 um with the frame kept, mirrored, a compact 20 percent
block of the layer displaced by 100 um, the layer read against another section's image). Every number comes from the package's own
`propose.entry.align` with the frame given and no search, as `tissuetie check` runs it. One JSON line per scenario.
Run on the cluster from benchmarks/sets/lung (run_section.py is imported for the row table and file extraction) with the
package on PYTHONPATH: python spot_real.py SET/SECTION --other SET/SECTION --out FILE"""
import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

SHIFTS = (15.0, 30.0, 45.0, 60.0, 100.0, 150.0)
LAYER_SHIFTS = (30.0, 60.0, 100.0, 150.0)
BLOCK_SHARE, BLOCK_UM, BLOCK_TRIALS = 0.2, 100.0, 2
SEED = 20261211


def prepared(run_section, key, scratch):
    row = run_section.load_row(Path(run_section.HERE / "sections.tsv"), key)
    entries = [e for e in json.loads(row["extract"]) if run_section.active(e, set())]
    run_section.extract(entries, scratch, False, False)
    _, check_args = run_section.arguments(row, set(), False, "")
    filled = run_section.fill(check_args, scratch, scratch / "out")
    flags = {filled[i]: filled[i + 1] for i in range(2, len(filled) - 1) if filled[i].startswith("--")}
    return row, filled[1], flags


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("row")
    ap.add_argument("--other", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--scratch", required=True)
    ap.add_argument("--only", default=None, help="a scenario name prefix, e.g. layer")
    a = ap.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sets" / "lung"))
    import run_section
    from tissuetie.inputs import read_molecular
    from tissuetie.propose import entry
    from tissuetie.settings import Settings
    from tissuetie.workflow import image_pixel_size

    scratch = Path(a.scratch)
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True)
    row, mol_arg, flags = prepared(run_section, a.row, scratch)
    other = run_section.load_row(Path(run_section.HERE / "sections.tsv"), a.other)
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
    handmade = json.loads(Path(row["handmade_archive"]).read_text())
    L, t = run_section.handmade_um(row, handmade, mol, he_um)
    xy = np.asarray(mol.xy, float)
    pitch = float(np.median(cKDTree(xy).query(xy, k=2)[0][:, 1]))
    centre = xy.mean(axis=0)

    def record(lin, shift=(0.0, 0.0)):
        m = np.eye(3)
        m[:2, :2] = lin
        m[:2, 2] = t + np.asarray(shift) + (L @ centre - lin @ centre)
        return {"matrix": m.tolist()}

    rng = np.random.default_rng(SEED)
    scenarios = [("correct", row["image"], xy, record(L), 0.0)]
    for s in SHIFTS:
        for k in range(2):
            ang = rng.uniform(0, 2 * np.pi)
            scenarios.append((f"shift{int(s)}", row["image"], xy, record(L, s * np.array([np.cos(ang), np.sin(ang)])), s))
    scenarios.append(("mirror", row["image"], xy, record(L @ np.diag([-1.0, 1.0])), 0.0))
    for k in range(BLOCK_TRIALS):
        centre_point = xy[rng.integers(len(xy))]
        inside = np.argsort(np.linalg.norm(xy - centre_point, axis=1))[:int(BLOCK_SHARE * len(xy))]
        ang = rng.uniform(0, 2 * np.pi)
        moved = xy.copy()
        moved[inside] += BLOCK_UM * np.array([np.cos(ang), np.sin(ang)])
        scenarios.append(("block100", row["image"], moved, record(L), BLOCK_UM))
    scenarios.append(("other_image", other["image"], xy, record(L), 0.0))
    for s in LAYER_SHIFTS:
        for k in range(2):
            ang = rng.uniform(0, 2 * np.pi)
            scenarios.append((f"layershift{int(s)}", row["image"], xy + s * np.array([np.cos(ang), np.sin(ang)]), record(L), s))
    if a.only:
        scenarios = [x for x in scenarios if x[0].startswith(a.only)]
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w") as fh:
        for name, image, pts, rec, s in scenarios:
            started = time.perf_counter()
            try:
                o = entry.align(pts, None, image, he_um_per_px=None, pairing=mol.pairing, unit=mol.unit, settings=Settings(),
                                seed=0, start=rec, search=False, start_source="supplied", supplied_files=mol.files)
                r = o["result"]
                m = r.get("measurement") or {}
                fp = (m.get("layer_footprint") or {})
                doc = {"tier": r.get("tier"), "residual_p90_um": r.get("residual_p90_um"), "covered_share": m.get("covered_share"),
                       "passed_share": m.get("passed_share"), "footprint": fp.get("against_matches"), "tissue": fp.get("against_tissue"),
                       "reason": m.get("reason"), "needs_review": o.get("needs_review")}
            except Exception as exc:
                doc = {"error": f"{type(exc).__name__}: {' '.join(str(exc).split())[:300]}"}
            fh.write(json.dumps({"row": a.row, "scenario": name, "shift_um": s, "pitch_um": round(pitch, 1), "n_points": len(pts),
                                 "wall_s": round(time.perf_counter() - started, 1), **doc}, default=str) + "\n")
            fh.flush()
    shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    main()
