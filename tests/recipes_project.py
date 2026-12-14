import shutil
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

from synthetic_registration import UM, make_slide, mirror, render_reference, spot_layer
from tissuetie.cli import main

WIDTH, HEIGHT = 3600, 3000
SHIFT_UM = (900.0, 600.0)


def _table(path: Path, xy: np.ndarray) -> Path:
    pd.DataFrame({"id": [f"{path.stem}_{i}" for i in range(len(xy))], "x": xy[:, 0], "y": xy[:, 1]}).to_csv(path, index=False)
    return path


def build(work: Path) -> dict:
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    slide = make_slide(work, width=WIDTH, height=HEIGHT)
    true = mirror(WIDTH * UM)
    ref, _ = render_reference(slide, true)
    cv2.imwrite(str(work / "reference.png"), cv2.cvtColor(ref, cv2.COLOR_RGB2BGR))
    spots = _table(work / "spots.csv", spot_layer(slide, true))
    cells = _table(work / "cells.csv", np.asarray(slide["cells"], float) + np.array(SHIFT_UM))
    image = work / "slide.ome.tiff"
    shutil.copy(slide["path"], image)
    slide["pyr"].close()
    out = work / "project"
    common = ["--image", str(image), "--out", str(out)]
    codes = {
        "S1": main(["align", str(spots), *common, "--section", "S1", "--reference", str(work / "reference.png"),
                    "--reference-um-per-px", "2.0", "--unit", "spots"]),
        "S2": main(["align", str(spots), *common, "--section", "S2", "--unit", "spots"]),
        "C1": main(["align", str(cells), *common, "--section", "C1", "--unit", "cells", "--pairing", "same_section"]),
    }
    return {"truth": true, "work": work, "project": out, "image": image, "spots": spots, "cells": cells, "reference": work / "reference.png",
            "codes": codes}
