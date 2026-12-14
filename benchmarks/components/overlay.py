import os, sys
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import sections as S
import pairs as PR
import matchers as MT
import run_planted as RP
import refine as R

OUT = S.WORK + "/overlays"


def label(img, text):
    cv2.rectangle(img, (0, 0), (img.shape[1], 26), (255, 255, 255), -1)
    cv2.putText(img, text, (6, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 1, cv2.LINE_AA)
    return img


def nuclei(ds, s, det, wi, half_um=100.0, scale=5):
    smp = R.Sample(ds, s)
    w = smp.win["windows"][wi]
    base = smp.base
    x0, y0, size = w["x0"], w["y0"], w["size_px"]
    cx, cy = (x0 + size / 2) * base, (y0 + size / 2) * base
    sl = C.open_slide(ds, s)
    px0, py0 = int(round((cx - half_um) / base)), int(round((cy - half_um) / base))
    n = int(round(2 * half_um / base))
    rgb = C.read_window(sl, px0, py0, n, n)
    rgb = cv2.resize(rgb, (n * scale, n * scale), interpolation=cv2.INTER_CUBIC)
    xs = np.load(smp.wd + "/nuclei_um.npy").astype(np.float64)
    P = C.apply(smp.T0, xs)
    d = np.load("%s/det/%s.npz" % (smp.wd, det))["xy_um"]
    for pts, col in ((P, (255, 255, 0)), (d, (0, 220, 255))):
        q = (pts - np.array([px0 * base, py0 * base])) / base * scale
        keep = (q[:, 0] >= 0) & (q[:, 1] >= 0) & (q[:, 0] < n * scale) & (q[:, 1] < n * scale)
        for x, y in q[keep]:
            cv2.circle(rgb, (int(x), int(y)), 7 if col[0] == 255 else 4, col, 2 if col[0] == 255 else -1, cv2.LINE_AA)
    label(rgb, "%s %s: Xenium nuclei (yellow rings) and %s detections (cyan dots), 200 um" % (ds, s, det))
    os.makedirs(OUT, exist_ok=True)
    p = "%s/nuclei_%s_%s_%s.jpg" % (OUT, ds, s, det)
    cv2.imwrite(p, cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 92])
    print(p)


def checker(a, b, k=64):
    h, w = b.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    m = (((yy // k) + (xx // k)) % 2 == 0)
    out = np.where(m, a, b)
    return out


def blend(ds, s, matcher="sift_coarse", planted="rot7"):
    spec = MT.SPECS[matcher]
    pair = PR.load_pair(ds, s, spec.work_um)
    a, b, w, ext, T = pair["a"], pair["b"], pair["work_um"], pair["extent_a_um"], pair["truth"]
    P = C.planted_set(ext)[planted]
    ap = C.warp_image(a, P, w)
    if spec.direct:
        M, n, amb, o, nm = RP.estimate_direct(spec, ap, b, w)
    else:
        M, n, amb, o, nm = RP.estimate_points(spec, ap, b, w)
    ec, ek, em = C.frame_error(M, P, T, ext)
    Sx = np.diag([1.0 / w, 1.0 / w, 1.0])
    panels = []
    for name, F in (("matcher frame", M @ P), ("independent answer", T)):
        Mpx = C.to_index(Sx @ F @ np.linalg.inv(Sx))
        aw = cv2.warpAffine(a, Mpx[:2], (b.shape[1], b.shape[0]), flags=cv2.INTER_LINEAR)
        c = checker(aw, b)
        c = cv2.cvtColor(c, cv2.COLOR_GRAY2RGB)
        panels.append(label(c, "%s %s %s: %s" % (ds, s, matcher, name)))
    sc = 1100.0 / max(panels[0].shape[:2])
    panels = [cv2.resize(p_, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA) for p_ in panels]
    img = np.concatenate(panels, 1)
    label(img, "%s %s planted %s: error vs independent answer centre %.1f um, corner max %.1f um, inliers %d" % (ds, s, planted, ec, ek, n))
    os.makedirs(OUT, exist_ok=True)
    p = "%s/blend_%s_%s_%s.jpg" % (OUT, ds, s, matcher)
    cv2.imwrite(p, cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 90])
    print(p)


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "nuclei":
        nuclei(sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5]))
    else:
        blend(sys.argv[2], sys.argv[3], *sys.argv[4:6])
