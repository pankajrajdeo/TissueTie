import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import smoke_lib


def superglue():
    import torch

    sys.path.insert(0, "<work>/src/SuperGluePretrainedNetwork")
    from models.matching import Matching

    config = {"superpoint": {"max_keypoints": 1024}, "superglue": {"weights": "outdoor"}}
    matching = Matching(config).eval().cuda()
    a, b = smoke_lib.random_pair()
    gray = lambda x: torch.from_numpy(x).float().mean(-1)[None, None].div(255).cuda()
    with torch.no_grad():
        pred = matching({"image0": gray(a), "image1": gray(b)})
    return {"matches": int((pred["matches0"][0] > -1).sum())}


if __name__ == "__main__":
    smoke_lib.run("superglue_outdoor_comparison_only", superglue)
