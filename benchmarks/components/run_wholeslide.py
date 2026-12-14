import os, sys, time
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import sections as S
import detectors as D

TILE_UM = 1000.0


def run(ds, s, name):
    out = "%s/ws_%s.npy" % (S.workdir(ds, s), name)
    if os.path.exists(out):
        return
    slide = S.slide_of(ds, s)
    base, (W, H) = C.pyramid_meta(ds, slide)
    sl = C.open_slide(ds, slide)
    mask = np.array(Image.open("%s/%s/pyramids/%s.mask.png" % (S.W, ds, slide)))
    mh, mw = mask.shape
    mum = base * W / mw
    tw = int(round(TILE_UM / base))
    fn = D.REGISTRY[name]
    pts = []
    t0 = time.time()
    n = 0
    for y in range(0, H, tw):
        for x in range(0, W, tw):
            w, h = min(tw, W - x), min(tw, H - y)
            mx0, mx1 = int(x * base / mum), max(int(x * base / mum) + 1, int((x + w) * base / mum))
            my0, my1 = int(y * base / mum), max(int(y * base / mum) + 1, int((y + h) * base / mum))
            frac = (mask[my0:my1, mx0:mx1] >= 128).mean() if mask[my0:my1, mx0:mx1].size else 0
            if frac < 0.1 or w < 200 or h < 200:
                continue
            xy, _ = fn(C.read_window(sl, x, y, w, h), base)
            pts.append((xy + np.array([x, y])) * base)
            n += 1
    P = np.concatenate(pts) if pts else np.zeros((0, 2))
    np.save(out, P.astype(np.float32))
    print(ds, s, name, "tiles", n, "points", len(P), round(time.time() - t0), flush=True)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], sys.argv[3])
