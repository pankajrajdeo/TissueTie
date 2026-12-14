import os
import numpy as np
import cv2

import common as C
import sections as S
import windows as Wn


def work_um_for(ds, s, floor=4.0, side=1536):
    slide = S.slide_of(ds, s)
    base, (W, H) = C.pyramid_meta(ds, slide)
    return float(max(floor, round(max(W, H) * base / side * 2) / 2))


def load_truth(ds, s):
    slide = S.slide_of(ds, s)
    base, _ = C.pyramid_meta(ds, slide)
    if S.kind(ds) == "visium":
        return np.array(C.load_json(S.workdir(ds, s) + "/prep.json")["truth_A_um_to_B_um"], float)
    return np.diag([base, base, 1.0]) @ Wn.adopted_matrix(ds, s)


def load_a(ds, s, work_um):
    wd = S.workdir(ds, s)
    if S.kind(ds) == "xenium":
        prep = C.load_json(wd + "/prep.json")
        u = prep["dapi_um_per_px"]
        d = np.load(wd + "/dapi.npy").astype(np.float32)
        x = np.log1p(d)
        x = C.resample(x, u / work_um)
        m = x > np.percentile(x, 50)
        a = C.norm_u8(x, 1, 99.7, True, m)
        return a, (d.shape[1] * u, d.shape[0] * u)
    prep = C.load_json(wd + "/prep.json")
    rgb = cv2.cvtColor(cv2.imread(wd + "/tissue_hires_image.png", cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
    hu = prep["hires_um_per_px"]
    ext = (rgb.shape[1] * hu, rgb.shape[0] * hu)
    g = cv2.cvtColor(C.resample(rgb, hu / work_um), cv2.COLOR_RGB2GRAY)
    g = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(g)
    return cv2.GaussianBlur(g, (0, 0), 1.0), ext


def load_b(ds, s, work_um):
    slide = S.slide_of(ds, s)
    rgb, um = C.read_he(ds, slide, work_um)
    if S.kind(ds) == "xenium":
        h = C.hematoxylin(rgb)
        m = rgb.min(2) < 235
        return C.norm_u8(h, 1, 99.7, True, m)
    g = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
    return cv2.GaussianBlur(g, (0, 0), 1.0)


def load_pair(ds, s, work_um=None):
    w = work_um or work_um_for(ds, s)
    a, ext = load_a(ds, s, w)
    b = load_b(ds, s, w)
    return {"a": a, "b": b, "work_um": w, "extent_a_um": ext, "truth": load_truth(ds, s)}
