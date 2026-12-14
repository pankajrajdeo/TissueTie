import json
import os
import sys

import numpy as np

CMP = "<work>/comparators"
V45 = "<work>/validation/V45"
sys.path.insert(0, CMP + "/code/common")
import geom as G
import runner as R
import score as S

SETTING = "c936bc65f"
SECTIONS = ["brain_gbm", "breast_5k", "cervix_5k", "crc_io", "heart", "liver_cancer", "ovary_5k", "prostate_5k", "tonsil_flh", "tonsil_rfh"]
STARTS = [("as_shipped", "none", "As shipped"), ("rotate30", "rot30", "Rotate 30"), ("flip", "flip", "Flip"),
          ("scale1.1", "scale1.1", "Scale 1.1"), ("crop70", "crop70", "Crop 70 (layer)")]


def run_dir(section, planted):
    if planted == "none":
        return f"{CMP}/work/runs/xen1/tissuetie/{SETTING}/A/none/{section}"
    group = "set3t" if section.startswith("tonsil") else "set3x"
    return f"{CMP}/work/runs/{group}/tissuetie/{SETTING}/A/{planted}/{section}"


def pair_dir(root, section):
    return f"{root}/project/sections/{section}/layer"


def truth(section, planted):
    inp = json.load(open(f"{CMP}/work/xen/{section}/inputs.json"))
    chain, layer0, exp0, _ = R.build_chain(inp, planted, "A")
    keep = np.ones(len(layer0), bool) if planted == "none" else chain.keep(layer0)
    layer, expect = layer0[keep], exp0[keep]
    return chain.forward(layer), expect


def error_of(record, pts, expect):
    from tissuetie.transforms import apply_transform
    e = S.landmark_error(apply_transform(record, pts), expect)
    return {"median_um": e["median_um"], "p90_um": e["p90_um"], "max_um": e["max_um"]}


def stage_seconds(stages, *names):
    return round(sum(s["wall_s"] for s in stages if s["stage"] in names), 2)
