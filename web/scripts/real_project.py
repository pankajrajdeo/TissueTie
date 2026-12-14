import json
import os
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [os.environ.get("TISSUETIE_SRC") or str(ROOT / "src"), str(ROOT / "tests")]

from synthetic_registration import UM, make_slide, mirror, render_reference, spot_layer

WIDTH, HEIGHT = 3600, 3000
SHIFT_UM = 100.0

from tissuetie.cli import main


def write_table(path: Path, xy: np.ndarray) -> Path:
    pd.DataFrame({"x": xy[:, 0], "y": xy[:, 1]}).to_csv(path, index=False)
    return path


def align(table: Path, slide: dict, out: Path, section: str, *extra: str) -> int:
    return main(["align", str(table), "--image", str(slide["path"]), "--out", str(out), "--section", section, *extra])


def build(work: Path) -> dict:
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    out = work / "project"
    slide = make_slide(work, width=WIDTH, height=HEIGHT)
    cells = np.asarray(slide["cells"], float)
    true = mirror(WIDTH * UM)
    ref, _ = render_reference(slide, true)
    cv2.imwrite(str(work / "reference.png"), cv2.cvtColor(ref, cv2.COLOR_RGB2BGR))
    spots = write_table(work / "spots.csv", spot_layer(slide, true))
    codes = {}
    codes["spots_with_reference"] = align(
        spots, slide, out, "spots-with-reference", "--reference", str(work / "reference.png"), "--reference-um-per-px", "2.0", "--unit", "spots"
    )
    partial = write_table(work / "spots_partial.csv", spot_layer(slide, true, region=(0, 0, 0.6 * WIDTH * UM, HEIGHT * UM)))
    codes["spots_partial"] = align(
        partial, slide, out, "spots-covering-part", "--reference", str(work / "reference.png"), "--reference-um-per-px", "2.0", "--unit", "spots"
    )
    codes["spots_without_reference"] = align(spots, slide, out, "spots-without-reference", "--unit", "spots")
    shifted = write_table(work / "spots_shifted.csv", spot_layer(slide, true) + np.array([SHIFT_UM, 0.0]))
    codes["spots_caution"] = align(
        shifted, slide, out, "spots-with-caution", "--reference", str(work / "reference.png"), "--reference-um-per-px", "2.0", "--unit", "spots"
    )
    write_table(work / "cells.csv", cells)
    far = cells + np.array([900.0, 600.0])
    codes["cells_displaced"] = align(write_table(work / "cells_displaced.csv", far), slide, out, "cells-displaced", "--unit", "cells", "--pairing", "same_section")
    slide["pyr"].close()
    return {
        "project": out,
        "codes": codes,
        "inputs": {
            "browse": str(work),
            "inspect": {"tissue_image": str(slide["path"]), "molecular": [str(work / "cells.csv")]},
        },
    }


if __name__ == "__main__":
    made = build(Path(sys.argv[1]))
    print(json.dumps({"project": str(made["project"]), "codes": made["codes"]}))
