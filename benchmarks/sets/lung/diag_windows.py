import argparse
import collections
import json
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_section as rs  # noqa: E402


def window_table(window_map, pyr, margin, w):
    from tissuetie.propose.nucleus_density import _he_nuclei

    rows = []
    for e in window_map:
        x0, y0 = e["x"] * w, e["y"] * w
        nuc = _he_nuclei(pyr, x0, y0, margin)
        inside = nuc[(nuc[:, 0] >= x0) & (nuc[:, 0] < x0 + w) & (nuc[:, 1] >= y0) & (nuc[:, 1] < y0 + w)] if len(nuc) else nuc
        rows.append({"x": e["x"], "y": e["y"], "state": e["state"], "n_layer_points": e["n_points"], "n_image_nuclei_in_window": int(len(inside)),
                     "n_image_nuclei_with_margin": int(len(nuc)), "length_um": e.get("length_um"), "reason": e.get("reason")})
    return rows


def summary(rows):
    states = collections.Counter(r["state"] for r in rows)
    reasons = collections.Counter((r["state"], r["reason"]) for r in rows if r["reason"])
    npts = np.array([r["n_layer_points"] for r in rows], float)
    nnuc = np.array([r["n_image_nuclei_in_window"] for r in rows], float)
    return {"n_windows": len(rows), "states": dict(states), "reasons": {f"{k[0]}: {k[1]}": v for k, v in reasons.items()},
            "layer_points_per_window": {"median": float(np.median(npts)), "p10": float(np.percentile(npts, 10)), "p90": float(np.percentile(npts, 90))},
            "image_nuclei_per_window": {"median": float(np.median(nnuc)), "p10": float(np.percentile(nnuc, 10)), "p90": float(np.percentile(nnuc, 90))}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("row")
    ap.add_argument("--results-root", required=True)
    ap.add_argument("--variant", default="main")
    ap.add_argument("--scratch-root", default=str(rs.ROOT / "scratch"))
    a = ap.parse_args()
    row = rs.load_row(Path(rs.HERE / "sections.tsv"), a.row)
    scratch = Path(a.scratch_root) / f"diag__{row['set']}__{row['section']}"
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    results = Path(a.results_root) / row["set"] / row["section"] / a.variant
    rs.extract(json.loads(row["extract"]), scratch, False)
    _, check_args = rs.arguments(row, set(), False, "")
    filled = rs.fill(check_args, scratch, results / "project")
    flags = {filled[i]: filled[i + 1] for i in range(2, len(filled) - 1) if filled[i].startswith("--")}
    from tissuetie.inputs import read_molecular
    from tissuetie.offsets import SEARCH_UM, WINDOW_UM
    from tissuetie.propose import entry
    from tissuetie.pyramid import Pyramid
    from tissuetie.settings import Settings
    from tissuetie.workflow import image_pixel_size

    kw = {}
    if "--reference" in flags:
        kw["reference_image"] = flags["--reference"]
    if "--pairing" in flags:
        kw["pairing"] = flags["--pairing"]
    mol = read_molecular(filled[1], **kw)
    he_um, _, _ = image_pixel_size(Path(row["image"]), None)
    handmade = json.loads(Path(row["handmade_archive"]).read_text())
    L, t = rs.handmade_um(row, handmade, mol, he_um)
    rec = {"matrix": [[float(L[0, 0]), float(L[0, 1]), float(t[0])], [float(L[1, 0]), float(L[1, 1]), float(t[1])], [0.0, 0.0, 1.0]]}
    outcome = entry.align(mol.xy, None, Path(row["image"]), he_um_per_px=None, pairing=mol.pairing, unit=mol.unit, settings=Settings(), seed=0,
                          start=rec, search=False, start_source="supplied", supplied_files=mol.files)
    result = outcome["result"]
    pyr = Pyramid(Path(row["image"]))
    out = {"row": a.row, "image": row["image"], "image_um_per_px": pyr.um_per_px, "n_layer_points": int(len(mol.xy)), "window_um": WINDOW_UM,
           "search_margin_um": SEARCH_UM}
    folder = results / "project" / "sections" / row["section"] / "layer"
    tool = json.loads((folder / "measurement.json").read_text())
    for name, doc in (("tool_final", tool.get("measurement") or {}), ("handmade_supplied", result.get("measurement") or {})):
        wm = doc.get("window_map") or []
        block = {"tier": (tool if name == "tool_final" else result).get("tier"), "covered_share": doc.get("covered_share"), "passed_share": doc.get("passed_share"),
                 "reason": doc.get("reason"), "route": doc.get("route")}
        if wm:
            rows = window_table(wm, pyr, SEARCH_UM, WINDOW_UM)
            block["summary"] = summary(rows)
            block["windows"] = rows
        out[name] = block
    (results / "diag_windows.json").write_text(json.dumps(out, indent=1, default=str))
    (results / "handmade_check_record.json").write_text(json.dumps({"tier": result.get("tier"), "measurement": result.get("measurement")}, indent=1, default=str))
    for name in ("tool_final", "handmade_supplied"):
        s = out[name].get("summary", {})
        print(a.row, name, out[name]["tier"], out[name]["covered_share"], s.get("states"), s.get("layer_points_per_window"), s.get("image_nuclei_per_window"))
    shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    main()
