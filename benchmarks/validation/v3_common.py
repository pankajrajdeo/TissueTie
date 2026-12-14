import hashlib, json, os, sys
import numpy as np

CMP = "<work>/comparators"
V23 = "<work>/validation/V23"
SETTING = "c936bc65f"
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, "..", "comparators", "common"), CMP + "/code/common"):
    if os.path.isdir(p):
        sys.path.insert(0, p)
        break

SET1 = ("crc_P1", "crc_P2", "crc_P5")
XEN2 = ("kidney_ccrcc", "lymph_node_5k", "mouse_femur_formic", "pancreas_cancer")
D_ASSIGN = (0.0, 0.5, 1.0, 2.0, 3.0, 4.0, 5.0, 7.5, 10.0, 15.0, 20.0, 28.0, 30.0)
D_CONTRAST = D_ASSIGN[:-1] + (30.0, 40.0, 60.0, 100.0)
D_BINS = (0.0, 2.0, 4.0, 8.0, 16.0, 28.0, 56.0, 100.0)
MATCH_UM = 4.0
TARGET_UM = 0.5


def runset(sid):
    return "set1" if sid in SET1 else "xen2" if sid in XEN2 else "xen1"


def inputs_path(sid):
    return f"{CMP}/work/{'set1' if sid in SET1 else 'xen'}/{sid}/inputs.json"


def run_dir(sid, tool, setting):
    return f"{CMP}/work/runs/{runset(sid)}/{tool}/{setting}/A/none/{sid}"


def angle(sid):
    return int(hashlib.sha256(sid.encode()).hexdigest()[:8], 16) / 2.0 ** 32 * 2.0 * np.pi


def directions(sid, n=4):
    a0 = angle(sid)
    return [np.array([np.cos(a0 + k * 2 * np.pi / n), np.sin(a0 + k * 2 * np.pi / n)]) for k in range(n)]


def nearest_level(shapes, base_um, target=TARGET_UM):
    h0 = shapes[0][0]
    best, bp = 0, None
    for k, s in enumerate(shapes):
        p = base_um * h0 / s[0]
        if bp is None or abs(np.log(p / target)) < abs(np.log(bp / target)):
            best, bp = k, p
    return best, bp


def mutual_index(placed, seg, radius):
    from scipy.spatial import cKDTree
    out = -np.ones(len(placed), dtype=np.int64)
    if len(placed) == 0 or len(seg) == 0:
        return out
    tp, ts = cKDTree(placed), cKDTree(seg)
    d1, i1 = ts.query(placed, distance_upper_bound=radius)
    d2, i2 = tp.query(seg, distance_upper_bound=radius)
    ok = i1 < len(seg)
    a = np.flatnonzero(ok)
    b = i1[a]
    good = i2[b] == a
    out[a[good]] = b[good]
    return out


def disc_ring_kernel(ps, disc_um=3.0, ring_in_um=6.0, ring_out_um=10.0):
    r = int(np.ceil(ring_out_um / ps)) + 1
    g = np.arange(-r, r + 1)
    d = np.hypot(*np.meshgrid(g, g)) * ps
    disc, ring = d <= disc_um, (d >= ring_in_um) & (d <= ring_out_um)
    k = np.zeros(d.shape, np.float32)
    k[disc] = 1.0 / disc.sum()
    k[ring] = -1.0 / ring.sum()
    return k, r


def bilinear(arr, u, v):
    h, w = arr.shape
    u0, v0 = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
    fu, fv = (u - u0).astype(np.float32), (v - v0).astype(np.float32)
    u0c, u1c = np.clip(u0, 0, w - 1), np.clip(u0 + 1, 0, w - 1)
    v0c, v1c = np.clip(v0, 0, h - 1), np.clip(v0 + 1, 0, h - 1)
    a, b = arr[v0c, u0c].astype(np.float32), arr[v0c, u1c].astype(np.float32)
    c, d = arr[v1c, u0c].astype(np.float32), arr[v1c, u1c].astype(np.float32)
    return (a * (1 - fu) + b * fu) * (1 - fv) + (c * (1 - fu) + d * fu) * fv


def hematoxylin_od(rgb):
    from tissuetie.stain import hed
    return np.maximum(hed(rgb[..., :3])[..., 0], 0.0).astype(np.float32)
