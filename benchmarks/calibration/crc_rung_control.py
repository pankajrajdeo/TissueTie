"""Per-rung displacement control on the development pair crc_P1. The placement the tool chose is moved rigidly by 12 um and by
25 um in two directions each; for every window the measurement reads, the rung that read it (the first read, the spacing
ladder, the scale-space detector, or the neighbours' median) is tabulated with the share of the report windows it still
reads, the share of those reads that report the planted displacement within 2 um, and the share that report an offset under
2 um (a false in-place reading). Only crc_P1 is used."""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from crc_detector import D, PRE  # noqa: E402

TOLERANCE_UM = 2.0
FALSE_IN_PLACE_MAX = 0.02
SHIFTS = [("12um_x", (12.0, 0.0)), ("12um_y", (0.0, 12.0)), ("25um_x", (25.0, 0.0)), ("25um_y", (0.0, 25.0))]
RUNGS = ("first_read", "gate_ladder", "multi_scale", "neighbour_median")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--transform", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    from tissuetie import align
    from tissuetie.project import record_from_doc
    from tissuetie.propose import nucleus_density as nd
    from tissuetie.pyramid import open_pyramid
    from tissuetie.tissue import POROUS, find_tissue
    from tissuetie.transforms import apply_transform

    nb = pd.read_parquet(D / "nucleus_boundaries.parquet")
    xy = nb.groupby("cell_id")[["vertex_x", "vertex_y"]].mean().to_numpy(float)
    chosen = np.asarray(apply_transform(record_from_doc(json.loads(Path(a.transform).read_text())), xy), float)
    rows = []
    with open_pyramid(D / f"{PRE}_he_image.ome.tif") as pyr:
        tissue = find_tissue(pyr, POROUS)
        windows = align.tissue_windows(tissue, nd.REPORT)
        for label, shift in [("in_place", (0.0, 0.0))] + SHIFTS:
            recs = align.window_records(pyr, chosen + np.asarray(shift), windows)
            measured = recs["state"] == align.MEASURED
            n_all = int(len(recs["state"]))
            off = recs["offset"]
            planted = np.hypot(off[:, 0] + shift[0], off[:, 1] + shift[1]) <= TOLERANCE_UM
            in_place = np.hypot(off[:, 0], off[:, 1]) < TOLERANCE_UM
            for rung in RUNGS:
                sel = measured & (np.asarray(recs["method"]) == rung)
                n = int(sel.sum())
                rows.append({"displacement": label, "rung": rung, "windows": n_all, "read": n,
                             "read_share_of_windows": round(n / max(n_all, 1), 4),
                             "within_2um_of_planted": int((sel & planted).sum()), "false_in_place": int((sel & in_place).sum()),
                             "within_2um_share_of_read": None if n == 0 else round(float((sel & planted).sum() / n), 4),
                             "false_in_place_share_of_read": None if n == 0 else round(float((sel & in_place).sum() / n), 4),
                             "false_in_place_share_of_windows": round(float((sel & in_place).sum() / max(n_all, 1)), 4)})
            print(label, json.dumps({r["rung"]: (r["read"], r["within_2um_of_planted"], r["false_in_place"]) for r in rows[-len(RUNGS):]}),
                  flush=True)
    f = pd.DataFrame(rows)
    f.to_csv(out / "rung_control.tsv", sep="\t", index=False)
    worst = f[f.displacement != "in_place"].groupby("rung").false_in_place_share_of_windows.max()
    print(f.to_string(index=False))
    print("max false in-place share of windows per rung:", json.dumps({k: float(v) for k, v in worst.items()}),
          "limit", FALSE_IN_PLACE_MAX)


if __name__ == "__main__":
    main()
