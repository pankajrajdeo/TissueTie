import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import smoke_lib


def lightglue_pair(name):
    def fn():
        import torch
        from lightglue import ALIKED, DISK, SIFT, LightGlue, SuperPoint
        from lightglue.utils import rbd

        extractors = {"aliked": ALIKED, "disk": DISK, "sift": SIFT, "superpoint": SuperPoint}
        extractor = extractors[name](max_num_keypoints=1024).eval().cuda()
        matcher = LightGlue(features=name).eval().cuda()
        a, b = smoke_lib.random_pair()
        to_tensor = lambda x: torch.from_numpy(x).permute(2, 0, 1).float().div(255).cuda()
        with torch.no_grad():
            fa = extractor.extract(to_tensor(a))
            fb = extractor.extract(to_tensor(b))
            out = rbd(matcher({"image0": fa, "image1": fb}))
        return {"keypoints": int(fa["keypoints"].shape[1]), "matches": int(out["matches"].shape[0])}

    return fn


if __name__ == "__main__":
    for name in ("aliked", "disk", "sift", "superpoint"):
        label = "lightglue_" + name + ("_comparison_only" if name == "superpoint" else "")
        smoke_lib.run(label, lightglue_pair(name))
