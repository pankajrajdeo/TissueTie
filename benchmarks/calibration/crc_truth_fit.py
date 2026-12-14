import json
import sys
import numpy as np

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from crc_development import landmarks


def main() -> None:
    layer, image = landmarks()
    out = {}
    for kind in ("similarity", "affine"):
        a = np.c_[layer, np.ones(len(layer))]
        if kind == "affine":
            m = np.linalg.lstsq(a, image, rcond=None)[0].T
        else:
            c0, c1 = layer.mean(0), image.mean(0)
            p, q = layer - c0, image - c1
            u, s, vt = np.linalg.svd(q.T @ p)
            d = np.diag([1, np.sign(np.linalg.det(u @ vt))])
            r = u @ d @ vt
            sc = (s * np.diag(d)).sum() / (p ** 2).sum()
            m = np.c_[sc * r, c1 - sc * r @ c0]
        res = np.hypot(*(a @ m.T - image).T)
        lin = m[:, :2]
        sv = np.linalg.svd(lin, compute_uv=False)
        out[kind] = {"rotation_deg": round(float(np.degrees(np.arctan2(lin[1, 0] - lin[0, 1], lin[0, 0] + lin[1, 1]))), 4),
                     "scale_mean_sv": round(float(sv.mean()), 6), "singular_values": [round(float(x), 6) for x in sv],
                     "det_sign": float(np.sign(np.linalg.det(lin))), "residual_um": [round(float(x), 2) for x in res]}
    print(json.dumps(out))


if __name__ == "__main__":
    main()
