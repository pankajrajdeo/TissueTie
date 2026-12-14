import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import smoke_lib


def hub_dinov2(name):
    def fn():
        import torch

        model = torch.hub.load("facebookresearch/dinov2", name).eval().cuda()
        x = torch.rand(1, 3, 224, 224).cuda()
        with torch.no_grad():
            out = model(x)
        return {"dim": int(out.shape[-1])}

    return fn


def hf_dinov2():
    import torch
    from transformers import AutoModel

    model = AutoModel.from_pretrained("facebook/dinov2-base").eval().cuda()
    x = torch.rand(1, 3, 224, 224).cuda()
    with torch.no_grad():
        out = model(pixel_values=x).last_hidden_state
    return {"tokens": int(out.shape[1]), "dim": int(out.shape[-1])}


if __name__ == "__main__":
    smoke_lib.run("dinov2_vits14_hub", hub_dinov2("dinov2_vits14"))
    smoke_lib.run("dinov2_vitb14_hub", hub_dinov2("dinov2_vitb14"))
    smoke_lib.run("dinov2_base_hf", hf_dinov2)
