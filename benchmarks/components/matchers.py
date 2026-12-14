import os, sys
import numpy as np
import cv2

from common import to_index, from_index

TT = "<work>"
_cache = {}


def _gray3(a):
    return np.repeat(a[..., None], 3, 2) if a.ndim == 2 else a


def _torch_gray(a, dev="cuda"):
    import torch
    return torch.from_numpy(a).float()[None, None].div(255).to(dev)


def _torch_rgb(a, dev="cuda"):
    import torch
    return torch.from_numpy(_gray3(a)).permute(2, 0, 1).float().div(255).to(dev)


def sift(a, b, nfeatures=15000, contrast=0.01, ratio=0.85):
    s = cv2.SIFT_create(nfeatures=nfeatures, contrastThreshold=contrast)
    ka, da = s.detectAndCompute(a, None)
    kb, db = s.detectAndCompute(b, None)
    if da is None or db is None or len(ka) < 10 or len(kb) < 10:
        return np.zeros((0, 2), np.float32), np.zeros((0, 2), np.float32)
    good = [p[0] for p in cv2.BFMatcher(cv2.NORM_L2).knnMatch(da, db, k=2) if len(p) == 2 and p[0].distance < ratio * p[1].distance]
    if not good:
        return np.zeros((0, 2), np.float32), np.zeros((0, 2), np.float32)
    return np.float32([ka[m.queryIdx].pt for m in good]), np.float32([kb[m.trainIdx].pt for m in good])


def lightglue(name):
    def fn(a, b):
        import torch
        from lightglue import ALIKED, DISK, SIFT, LightGlue, SuperPoint
        from lightglue.utils import rbd
        key = "lg_" + name
        if key not in _cache:
            ext = {"aliked": ALIKED, "disk": DISK, "sift": SIFT, "superpoint": SuperPoint}[name](max_num_keypoints=4096).eval().cuda()
            _cache[key] = (ext, LightGlue(features=name).eval().cuda())
        ext, mt = _cache[key]
        with torch.no_grad():
            fa, fb = ext.extract(_torch_rgb(a)), ext.extract(_torch_rgb(b))
            out = rbd(mt({"image0": fa, "image1": fb}))
        m = out["matches"].cpu().numpy()
        ka, kb = rbd(fa)["keypoints"].cpu().numpy(), rbd(fb)["keypoints"].cpu().numpy()
        return ka[m[:, 0]].astype(np.float32), kb[m[:, 1]].astype(np.float32)
    return fn


def _pad8(a):
    h, w = a.shape[:2]
    H, W = (h + 7) // 8 * 8, (w + 7) // 8 * 8
    return cv2.copyMakeBorder(a, 0, H - h, 0, W - w, cv2.BORDER_CONSTANT, value=0)


def loftr(a, b):
    import torch
    from kornia.feature import LoFTR
    if "loftr" not in _cache:
        _cache["loftr"] = LoFTR(pretrained="outdoor").eval().cuda()
    with torch.no_grad():
        o = _cache["loftr"]({"image0": _torch_gray(_pad8(a)), "image1": _torch_gray(_pad8(b))})
    conf = o["confidence"].cpu().numpy()
    keep = conf >= 0.5
    return o["keypoints0"].cpu().numpy()[keep].astype(np.float32), o["keypoints1"].cpu().numpy()[keep].astype(np.float32)


def roma(a, b):
    import torch
    from PIL import Image
    from romatch import roma_outdoor
    if "roma" not in _cache:
        _cache["roma"] = roma_outdoor(device="cuda", coarse_res=560, upsample_res=(864, 864), use_custom_corr=False)
    m = _cache["roma"]
    ha, wa = a.shape[:2]
    hb, wb = b.shape[:2]
    with torch.no_grad():
        warp, cert = m.match(Image.fromarray(_gray3(a)), Image.fromarray(_gray3(b)), device="cuda")
        mt, c = m.sample(warp, cert, num=5000)
        ka, kb = m.to_pixel_coordinates(mt, ha, wa, hb, wb)
    keep = (c > 0.05).cpu().numpy() if hasattr(c, "cpu") else slice(None)
    return ka.cpu().numpy()[keep].astype(np.float32) - 0.5, kb.cpu().numpy()[keep].astype(np.float32) - 0.5


def xfeat(a, b):
    sys.path.insert(0, TT + "/src/accelerated_features")
    from modules.xfeat import XFeat
    if "xfeat" not in _cache:
        _cache["xfeat"] = XFeat(top_k=4096)
    m0, m1 = _cache["xfeat"].match_xfeat(_gray3(a), _gray3(b), top_k=4096)
    return np.asarray(m0, np.float32), np.asarray(m1, np.float32)


def superglue(a, b):
    import torch
    sys.path.insert(0, TT + "/src/SuperGluePretrainedNetwork")
    from models.matching import Matching
    if "sg" not in _cache:
        _cache["sg"] = Matching({"superpoint": {"max_keypoints": 4096}, "superglue": {"weights": "outdoor"}}).eval().cuda()
    with torch.no_grad():
        p = _cache["sg"]({"image0": _torch_gray(a), "image1": _torch_gray(b)})
    m0 = p["matches0"][0].cpu().numpy()
    k0, k1 = p["keypoints0"][0].cpu().numpy(), p["keypoints1"][0].cpu().numpy()
    ok = m0 > -1
    return k0[ok].astype(np.float32), k1[m0[ok]].astype(np.float32)


def _dino_model(name):
    import torch
    key = "dino_" + name
    if key in _cache:
        return _cache[key]
    if name == "dinov2_vitb14":
        m = torch.hub.load("facebookresearch/dinov2", "dinov2_vitb14").eval().cuda()
        mean, std = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
        fwd = lambda x: m.forward_features(x)["x_norm_patchtokens"]
    elif name == "hoptimus0":
        import timm
        from safetensors.torch import load_file
        import glob
        m = timm.create_model("vit_giant_patch14_reg4_dinov2", img_size=224, num_classes=0, init_values=1e-5, mlp_ratio=5.33334, global_pool="", dynamic_img_size=True)
        sd = load_file(glob.glob("<work>/LungChat/.models/h_optimus_0/*/model.safetensors")[0])
        m.load_state_dict(sd, strict=True)
        m = m.eval().cuda().half()
        mean, std = (0.707223, 0.578729, 0.703617), (0.211883, 0.230117, 0.177517)
        fwd = lambda x: m.forward_features(x.half())[:, 5:].float()
    _cache[key] = (fwd, mean, std)
    return _cache[key]


def dense_dino(name, side=1260):
    def fn(a, b):
        import torch
        fwd, mean, std = _dino_model(name)

        def feats(img):
            h, w = img.shape[:2]
            s = min(1.0, side / max(h, w))
            H, W = max(14, int(round(h * s / 14)) * 14), max(14, int(round(w * s / 14)) * 14)
            x = cv2.resize(_gray3(img), (W, H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
            x = (x - np.array(mean, np.float32)) / np.array(std, np.float32)
            t = torch.from_numpy(x).permute(2, 0, 1)[None].cuda()
            with torch.no_grad():
                f = fwd(t)[0]
            f = torch.nn.functional.normalize(f, dim=-1)
            gy, gx = H // 14, W // 14
            ys, xs = np.mgrid[0:gy, 0:gx]
            pts = np.stack([(xs.ravel() + 0.5) * 14 * w / W - 0.5, (ys.ravel() + 0.5) * 14 * h / H - 0.5], 1).astype(np.float32)
            return f, pts

        fa, pa = feats(a)
        fb, pb = feats(b)
        sim = fa @ fb.T
        ab = sim.argmax(1)
        ba = sim.argmax(0)
        idx = torch.arange(len(fa), device=sim.device)
        mutual = ba[ab] == idx
        s = sim[idx, ab]
        keep = (mutual & (s > 0.3)).cpu().numpy()
        ab = ab.cpu().numpy()
        return pa[keep], pb[ab[keep]]
    return fn


def _fft_signal(a, sigma_px):
    x = a.astype(np.float32)
    return cv2.GaussianBlur(x, (0, 0), sigma_px)


def fft_orient(a, b, work_um, coarse_um=16.0, step_deg=5.0, sigma_um=24.0):
    f = work_um / coarse_um
    sa = _fft_signal(cv2.resize(a, None, fx=f, fy=f, interpolation=cv2.INTER_AREA), sigma_um / coarse_um)
    sb = _fft_signal(cv2.resize(b, None, fx=f, fy=f, interpolation=cv2.INTER_AREA), sigma_um / coarse_um)
    ha, wa = sa.shape
    hb, wb = sb.shape
    pad = int(0.5 * max(ha, wa))
    sbp = cv2.copyMakeBorder(sb, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=float(sb.mean()))
    results = []
    for mirror in (0, 1):
        src = sa[:, ::-1] if mirror else sa
        for deg in np.arange(0, 360, step_deg):
            c = (wa / 2.0, ha / 2.0)
            R = to_index(np.vstack([cv2.getRotationMatrix2D(c, float(deg), 1.0), [0, 0, 1]]))[:2]
            rot = cv2.warpAffine(np.ascontiguousarray(src), R, (wa, ha), flags=cv2.INTER_LINEAR, borderValue=float(src.mean()))
            if rot.shape[0] > sbp.shape[0] or rot.shape[1] > sbp.shape[1]:
                continue
            res = cv2.matchTemplate(sbp, rot, cv2.TM_CCOEFF_NORMED)
            _, mx, _, loc = cv2.minMaxLoc(res)
            results.append((float(mx), mirror, float(deg), loc[0] - pad, loc[1] - pad))
    results.sort(reverse=True)
    best = results[0]
    second = next((r for r in results[1:] if r[1] != best[1] or min(abs(r[2] - best[2]), 360 - abs(r[2] - best[2])) > 15), None)
    amb = float(second[0] / best[0]) if second and best[0] > 0 else 1.0
    score, mirror, deg, tx, ty = best
    c = np.array([wa / 2.0, ha / 2.0])
    Rc = cv2.getRotationMatrix2D((float(c[0]), float(c[1])), float(deg), 1.0)
    M_src = np.vstack([Rc, [0, 0, 1]])
    pre = np.eye(3)
    if mirror:
        pre = np.array([[-1, 0, wa], [0, 1, 0], [0, 0, 1.0]])
    T = np.array([[1, 0, tx], [0, 1, ty], [0, 0, 1.0]])
    M_coarse_px = T @ M_src @ pre
    S = np.diag([1 / f, 1 / f, 1.0])
    M_work_px = S @ M_coarse_px @ np.linalg.inv(S)
    M_um = np.diag([work_um, work_um, 1.0]) @ M_work_px @ np.diag([1 / work_um, 1 / work_um, 1.0])
    return M_um, score, amb


def refine_sift(a, b, work_um, M_um, ratio=0.8, thr_px=3.0):
    Mpx = to_index(np.diag([1 / work_um, 1 / work_um, 1.0]) @ M_um @ np.diag([work_um, work_um, 1.0]))
    h, w = b.shape[:2]
    aw = cv2.warpAffine(a, Mpx[:2], (w, h), flags=cv2.INTER_LINEAR, borderValue=0)
    pa, pb = sift(aw, b, nfeatures=15000, contrast=0.01, ratio=ratio)
    if len(pa) < 6:
        return M_um, 0
    Mr, inl = cv2.estimateAffinePartial2D(pa, pb, method=cv2.RANSAC, ransacReprojThreshold=thr_px, maxIters=10000, confidence=0.9999)
    if Mr is None or inl.sum() < 12:
        return M_um, int(inl.sum()) if Mr is not None else 0
    Mc = from_index(np.vstack([Mr, [0, 0, 1]]))
    R_um = np.diag([work_um, work_um, 1.0]) @ Mc @ np.diag([1 / work_um, 1 / work_um, 1.0])
    return R_um @ M_um, int(inl.sum())


class Spec:
    def __init__(self, name, fn=None, orients=("identity", "flip_x"), work_um=None, ship="optional", device="gpu", direct=None):
        self.name, self.fn, self.orients, self.work_um, self.ship, self.device, self.direct = name, fn, orients, work_um, ship, device, direct


ALL8 = ("identity", "flip_x", "flip_y", "rot180", "transpose", "rot90", "rot270", "anti_transpose")
SPECS = {
    "sift_current": Spec("sift_current", lambda a, b: sift(a, b, 15000, 0.01, 0.85), work_um=2.0, ship="classical", device="cpu"),
    "sift_coarse": Spec("sift_coarse", lambda a, b: sift(a, b, 15000, 0.01, 0.8), ship="classical", device="cpu"),
    "lightglue_aliked": Spec("lightglue_aliked", lightglue("aliked"), ALL8),
    "lightglue_disk": Spec("lightglue_disk", lightglue("disk"), ALL8),
    "lightglue_sift": Spec("lightglue_sift", lightglue("sift"), ALL8),
    "lightglue_superpoint": Spec("lightglue_superpoint", lightglue("superpoint"), ALL8, ship="comparison"),
    "loftr": Spec("loftr", loftr, ALL8),
    "roma": Spec("roma", roma, ALL8),
    "xfeat": Spec("xfeat", xfeat, ALL8),
    "superglue": Spec("superglue", superglue, ALL8, ship="comparison"),
    "dinov2_b": Spec("dinov2_b", dense_dino("dinov2_vitb14"), ALL8),
    "hoptimus0": Spec("hoptimus0", dense_dino("hoptimus0"), ALL8, ship="comparison"),
    "fft_orient": Spec("fft_orient", direct="fft", ship="classical", device="cpu"),
    "fft_orient_sift": Spec("fft_orient_sift", direct="fft_sift", ship="classical", device="cpu"),
}
