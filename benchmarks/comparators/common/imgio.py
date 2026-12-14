import numpy as np
import cv2
import tifffile


def read_level(path, base_um, w, channel=None):
    with tifffile.TiffFile(path) as t:
        levels = t.series[0].levels
        h0 = levels[0].shape[levels[0].axes.index("Y")]
        best, px = 0, base_um
        for k, lv in enumerate(levels):
            p = base_um * h0 / lv.shape[lv.axes.index("Y")]
            if p <= w * 1.0001:
                best, px = k, p
        lv = levels[best]
        a = lv.asarray()
        if channel is not None:
            a = a[channel]
    return a, px


def to_w(a, px, w):
    s = px / w
    H, Wd = a.shape[:2]
    nW, nH = int(round(Wd * s)), int(round(H * s))
    if nW == Wd and nH == H:
        return a, (px, px)
    Wc, Hc = int(round(nW / s)), int(round(nH / s))
    Wc, Hc = min(Wc, Wd), min(Hc, H)
    interp = cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR
    out = cv2.resize(np.ascontiguousarray(a[:Hc, :Wc]), (nW, nH), interpolation=interp)
    return out, (Wc * px / nW, Hc * px / nH)
