import json, os, re
import numpy as np
import cv2
import tifffile


_STATE = {}


def args(extra=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs"); ap.add_argument("--points"); ap.add_argument("--out"); ap.add_argument("--setting", default="default")
    for e in extra or []:
        ap.add_argument(e)
    a = ap.parse_args()
    inp = json.load(open(a.inputs))
    _STATE["inp"] = inp
    return a, inp


def gray_u8(img, invert=False):
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    if img.dtype != np.uint8:
        lo, hi = np.percentile(img[::4, ::4], [1, 99.5])
        img = np.clip((img.astype(np.float32) - lo) / max(hi - lo, 1e-6), 0, 1)
        img = (img * 255).astype(np.uint8)
    return 255 - img if invert else img


def load(inp):
    return tifffile.imread(inp["mol"]), tifffile.imread(inp["he"])


def done(out, **raw):
    raw.setdefault("status", "ok")
    raw.setdefault("manual_steps", 0)
    json.dump(raw, open(out + "/raw.json", "w"))


def not_applicable(out, reason):
    blocked = (_STATE.get("inp") or {}).get("blocked_native")
    if blocked and "nuclear fluorescence" not in reason:
        reason = blocked
    json.dump({"status": "not_applicable", "reason": reason}, open(out + "/raw.json", "w"))


def he_invert(inp):
    return inp.get("mol_kind", "dapi") != "brightfield"


def needs_fluorescence(inp, out, tool):
    if inp.get("mol_kind") == "brightfield":
        not_applicable(out, f"{tool} takes a nuclear fluorescence image of the layer; this layer's own image is a brightfield photograph")
        return True
    return False
