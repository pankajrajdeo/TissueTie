import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sets" / "lung"))
import run_section as rs  # noqa: E402

from tissuetie.inputs import read_molecular  # noqa: E402
from tissuetie.project import record_from_doc  # noqa: E402
from tissuetie.transforms import apply_transform  # noqa: E402
from tissuetie.workflow import image_pixel_size  # noqa: E402


def distances(rec, xy, hand) -> dict:
    d = np.hypot(*(np.asarray(apply_transform(rec, xy), float) - hand).T)
    return {"median_um": round(float(np.median(d)), 3), "p90_um": round(float(np.percentile(d, 90)), 3)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("row")
    ap.add_argument("--variant", default="main")
    ap.add_argument("--extra", default="")
    ap.add_argument("--results-root", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    row = rs.load_row(rs.HERE / "sections.tsv", a.row)
    folder = Path(a.results_root) / row["set"] / row["section"] / a.variant / "project" / "sections" / row["section"] / "layer"
    doc = json.loads((folder / "transform.json").read_text())
    measurement = json.loads((folder / "measurement.json").read_text())
    with tempfile.TemporaryDirectory(dir=str(rs.ROOT.parent / "calibration" / "scratch2")) as tmp:
        scratch = Path(tmp)
        rs.extract([e for e in json.loads(row["extract"]) if rs.active(e, set())], scratch, False, False)
        _, check_args = rs.arguments(row, set(), False, a.extra, "")
        filled = rs.fill(check_args, scratch, scratch / "out")
        flags = {filled[i]: filled[i + 1] for i in range(2, len(filled) - 1) if filled[i].startswith("--")}
        kw = {}
        for flag, name, cast in (("--reference", "reference_image", str), ("--pairing", "pairing", str),
                                 ("--platform", "platform", str), ("--unit", "unit", str),
                                 ("--reference-um-per-px", "reference_um_per_px", float),
                                 ("--reference-kind", "reference_kind", str), ("--scalefactors", "scalefactors_file", str),
                                 ("--table", "table_name", str), ("--coordinate-um-per-px", "coordinate_um_per_px", float)):
            if flag in flags:
                kw[name] = cast(flags[flag])
        declared = float(flags["--um-per-px"]) if "--um-per-px" in flags else None
        mol = read_molecular(filled[1], **kw)
        he_um, _, _ = image_pixel_size(Path(row["image"]), declared)
        handmade = json.loads(Path(row["handmade_archive"]).read_text())
        xy, _ = rs.sample(mol.xy)
        lin, shift = rs.handmade_um(row, handmade, mol, he_um)
        hand = xy @ lin.T + shift
    tool = record_from_doc(doc)
    search = measurement.get("search") or {}
    start = measurement.get("start")
    start_rec = {"matrix": np.vstack([np.asarray(start["matrix"], float).reshape(-1, 3)[:2], [0, 0, 1]]).tolist()} \
        if start and start.get("matrix") is not None else tool
    cands = []
    for c in search.get("candidates") or measurement.get("candidates") or []:
        rec = c.get("transform")
        if not rec or not (rec.get("matrix") or rec.get("base_matrix")):
            continue
        base_only = bool(rec.get("warp"))
        if base_only:
            rec = {"matrix": rec["base_matrix"]}
        cands.append({"candidate": c.get("candidate") or c.get("name"), "flexibility": c.get("flexibility"),
                      "tier": c.get("tier"), "covered_share": c.get("covered_share"),
                      "observed_p90_um": c.get("observed_p90_um"), "affine_part_only": base_only,
                      "from_handmade": distances(rec, xy, hand)})
    out = {"row": a.row, "variant": a.variant, "n_points": int(len(xy)), "tool_from_handmade": distances(tool, xy, hand),
           "start_from_handmade": distances(start_rec, xy, hand), "start_in_record": bool(start),
           "chosen": search.get("chosen"), "kept": search.get("kept"), "candidates": cands}
    Path(a.out).write_text(json.dumps(out, indent=1))
    print(json.dumps({k: out[k] for k in ("row", "tool_from_handmade", "start_from_handmade")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
