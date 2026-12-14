import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import smoke_lib


def xfeat():
    import torch

    sys.path.insert(0, "<work>/src/accelerated_features")
    from modules.xfeat import XFeat

    model = XFeat(top_k=2048)
    a, b = smoke_lib.random_pair()
    with torch.no_grad():
        m0, m1 = model.match_xfeat(a, b, top_k=2048)
    return {"matches": int(len(m0)), "device": str(model.dev)}


if __name__ == "__main__":
    smoke_lib.run("xfeat", xfeat)
