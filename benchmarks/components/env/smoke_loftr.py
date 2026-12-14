import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import smoke_lib


def loftr(name):
    def fn():
        import torch
        from kornia.feature import LoFTR

        matcher = LoFTR(pretrained=name).eval().cuda()
        a, b = smoke_lib.random_pair()
        gray = lambda x: torch.from_numpy(x).float().mean(-1)[None, None].div(255).cuda()
        with torch.no_grad():
            out = matcher({"image0": gray(a), "image1": gray(b)})
        return {"matches": int(out["keypoints0"].shape[0])}

    return fn


if __name__ == "__main__":
    for name in ("outdoor", "indoor"):
        smoke_lib.run("loftr_" + name, loftr(name))
