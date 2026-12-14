import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import smoke_lib


def roma():
    import torch
    from PIL import Image
    from romatch import roma_outdoor

    model = roma_outdoor(device="cuda", coarse_res=560, upsample_res=(560, 560), use_custom_corr=False)
    a, b = smoke_lib.random_pair()
    ia, ib = Image.fromarray(a), Image.fromarray(b)
    with torch.no_grad():
        warp, certainty = model.match(ia, ib, device="cuda")
        matches, cert = model.sample(warp, certainty, num=1000)
    return {"sampled": int(matches.shape[0])}


if __name__ == "__main__":
    smoke_lib.run("roma_outdoor", roma)
