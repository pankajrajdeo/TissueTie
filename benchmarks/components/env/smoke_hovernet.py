import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import smoke_lib

ROOT = "<work>"
sys.path.insert(0, ROOT + "/hover_pkgs")
sys.path.insert(0, ROOT + "/src/hover_net")


def hovernet(weights, mode, nr_types):
    def fn():
        import torch
        from models.hovernet.net_desc import HoVerNet

        net = HoVerNet(input_ch=3, nr_types=nr_types, mode=mode)
        state = torch.load(ROOT + "/cache/hover_net/" + weights, map_location="cpu", weights_only=False)["desc"]
        state = {(k[7:] if k.startswith("module.") else k): v for k, v in state.items()}
        net.load_state_dict(state)
        net = net.eval().cuda()
        size = 256 if mode == "fast" else 270
        x = torch.from_numpy(smoke_lib.random_image(size=size)).permute(2, 0, 1)[None].float().cuda()
        with torch.no_grad():
            out = net(x)
        detail = {k: list(v.shape) for k, v in out.items()}
        try:
            from models.hovernet import post_proc  # noqa: F401

            detail["post_proc_import"] = "ok"
        except Exception as exc:
            detail["post_proc_import"] = "%s: %s" % (type(exc).__name__, str(exc)[:200])
        return detail

    return fn


if __name__ == "__main__":
    smoke_lib.run("hovernet_fast_pannuke", hovernet("hovernet_fast_pannuke_type_tf2pytorch.tar", "fast", 6))
    smoke_lib.run("hovernet_original_consep", hovernet("hovernet_original_consep_type_tf2pytorch.tar", "original", 5))
