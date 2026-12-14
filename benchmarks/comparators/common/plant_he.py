import argparse, json, os, sys, time
import numpy as np
import cv2
import tifffile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geom as G

STRIDE = 32
TILE = 1024
BLOCK = 4096


def open_level0(path):
    t = tifffile.TiffFile(path)
    se = t.series[0]
    z = se.levels[0].aszarr()
    import zarr
    arr = zarr.open(z, mode="r")
    if isinstance(arr, zarr.Group):
        arr = arr["0"]
    return t, arr, se.axes


def read_window(arr, axes, ya, yb, xa, xb):
    if axes.startswith("YX"):
        a = np.asarray(arr[ya:yb, xa:xb])
    else:
        a = np.moveaxis(np.asarray(arr[:, ya:yb, xa:xb]), 0, -1)
    return np.ascontiguousarray(a[..., :3])


def coarse_source_map(P, out_h, out_w, w, off):
    ny, nx = out_h // STRIDE + 2, out_w // STRIDE + 2
    ii, jj = np.meshgrid(np.arange(ny) * STRIDE, np.arange(nx) * STRIDE, indexing="ij")
    out_um = np.stack([(jj.ravel() + 0.5) * w, (ii.ravel() + 0.5) * w], 1) + off
    src = out_um if P.crop is not None else P.inverse(out_um)
    sx = (src[:, 0] / w - 0.5).reshape(ny, nx).astype(np.float32)
    sy = (src[:, 1] / w - 0.5).reshape(ny, nx).astype(np.float32)
    return sx, sy


def block_maps(csx, csy, r0, r1, c0, c1):
    cx = (np.arange(c0, c1, dtype=np.float32) / STRIDE)[None, :].repeat(r1 - r0, 0)
    cy = (np.arange(r0, r1, dtype=np.float32) / STRIDE)[:, None].repeat(c1 - c0, 1)
    mx = cv2.remap(csx, cx, cy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    my = cv2.remap(csy, cx, cy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return mx, my


def plant(src, dst, planted, extent_um, he_um, seed=0, fill=255):
    t, arr, axes = open_level0(src)
    if axes.startswith("YX"):
        H0, W0 = arr.shape[0], arr.shape[1]
    else:
        H0, W0 = arr.shape[1], arr.shape[2]
    P = G.Planted(planted, extent_um, seed=seed)
    off, size = G.he_canvas(P, extent_um)
    if P.crop is not None:
        H, W = P.out_size_px((H0, W0), he_um)
    else:
        H, W = int(np.ceil(size[1] / he_um)), int(np.ceil(size[0] / he_um))
    csx, csy = coarse_source_map(P, H, W, he_um, off)
    nlev = 1
    while max(-(-H // 2 ** nlev), -(-W // 2 ** nlev)) > 400:
        nlev += 1
    nlev += 1
    levels = [None] + [np.full((-(-H // 2 ** k), -(-W // 2 ** k), 3), fill, np.uint8) for k in range(1, nlev)]

    def strips():
        for r0 in range(0, H, TILE):
            r1 = min(H, r0 + TILE)
            strip = np.full((TILE, -(-W // TILE) * TILE, 3), fill, np.uint8)
            for c0 in range(0, W, BLOCK):
                c1 = min(W, c0 + BLOCK)
                mx, my = block_maps(csx, csy, r0, r1, c0, c1)
                xa, xb = int(np.floor(mx.min())) - 2, int(np.ceil(mx.max())) + 3
                ya, yb = int(np.floor(my.min())) - 2, int(np.ceil(my.max())) + 3
                xa, ya = max(xa, 0), max(ya, 0)
                xb, yb = min(xb, W0), min(yb, H0)
                if xb <= xa or yb <= ya:
                    continue
                win = read_window(arr, axes, ya, yb, xa, xb)
                out = cv2.remap(win, mx - xa, my - ya, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(fill, fill, fill))
                strip[: r1 - r0, c0:c1] = out
            body = strip[: r1 - r0, :W]
            for k in range(1, nlev):
                f = 2 ** k
                th, tw = -(-(r1 - r0) // f), -(-W // f)
                lv = cv2.resize(body, (tw, th), interpolation=cv2.INTER_AREA)
                y0 = r0 // f
                levels[k][y0:y0 + th, :tw] = lv[: levels[k].shape[0] - y0]
            for c0 in range(0, strip.shape[1], TILE):
                yield strip[:, c0:c0 + TILE]

    md = {"axes": "YXS", "PhysicalSizeX": he_um, "PhysicalSizeY": he_um, "PhysicalSizeXUnit": "µm", "PhysicalSizeYUnit": "µm"}
    with tifffile.TiffWriter(dst, bigtiff=True, ome=True) as tw:
        tw.write(strips(), shape=(H, W, 3), dtype="uint8", tile=(TILE, TILE), compression="zlib", photometric="rgb", subifds=nlev - 1, metadata=md)
        for k in range(1, nlev):
            tw.write(levels[k], tile=(TILE, TILE), compression="zlib", photometric="rgb", subfiletype=1)
    t.close()
    return {"shape_hw": [H, W], "levels": nlev, "bytes": os.path.getsize(dst), "canvas_offset_um": [float(off[0]), float(off[1])]}


def selftest(tmp):
    H0, W0, w = 3000, 4100, 0.27
    img = np.full((H0, W0, 3), 255, np.uint8)
    dots = [(1000, 700), (3500, 1900), (500, 2500), (30, 30), (4070, 30), (30, 2970), (4070, 2970)]
    for x, y in dots:
        cv2.circle(img, (x, y), 6, (10, 10, 10), -1)
    src = os.path.join(tmp, "src.ome.tif")
    tifffile.imwrite(src, img, photometric="rgb", tile=(256, 256), compression="zlib", metadata={"axes": "YXS"})
    ext = [W0 * w, H0 * w]
    res = {}
    for name in ("flip", "rot90", "rot180", "rot5", "rot30", "scale1.1", "offset10pct", "crop70", "warp"):
        dst = os.path.join(tmp, f"{name}.ome.tif")
        info = plant(src, dst, name, ext, w)
        out = tifffile.imread(dst)
        P = G.Planted(name, ext, seed=0)
        off, _ = G.he_canvas(P, ext)
        errs = []
        for x, y in dots:
            um = np.array([[(x + 0.5) * w, (y + 0.5) * w]])
            if P.crop is not None and not P.keep(um)[0]:
                continue
            q = (P.forward(um)[0] - off) / w - 0.5
            xa, ya = int(round(q[0])), int(round(q[1]))
            if name.startswith("rot") and not (0 <= q[0] < out.shape[1] and 0 <= q[1] < out.shape[0]):
                errs.append("OUTSIDE CANVAS")
                continue
            if not (20 <= xa < out.shape[1] - 20 and 20 <= ya < out.shape[0] - 20):
                errs.append("near edge, inside canvas")
                continue
            win = out[ya - 15:ya + 16, xa - 15:xa + 16, 0].astype(float)
            m = win < 128
            if not m.any():
                errs.append(None); continue
            yy, xx = np.nonzero(m)
            errs.append(float(np.hypot(xx.mean() - 15 + xa - q[0], yy.mean() - 15 + ya - q[1])) * w)
        t = tifffile.TiffFile(dst)
        res[name] = {"errs_um": errs, "shape": list(out.shape), "levels": [list(l.shape) for l in t.series[0].levels], "ome_px": t.ome_metadata.count("PhysicalSizeX") if t.ome_metadata else 0}
        os.remove(dst)
    print(json.dumps(res))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src")
    ap.add_argument("--dst")
    ap.add_argument("--planted")
    ap.add_argument("--extent_um", nargs=2, type=float)
    ap.add_argument("--he_um", type=float)
    ap.add_argument("--selftest")
    a = ap.parse_args()
    if a.selftest:
        selftest(a.selftest)
    else:
        t0 = time.time()
        info = plant(a.src, a.dst, a.planted, a.extent_um, a.he_um)
        info["plant_s"] = round(time.time() - t0, 1)
        print(json.dumps(info))
