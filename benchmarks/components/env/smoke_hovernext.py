import os
import runpy
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import smoke_lib

ROOT = "<work>"
sys.path.insert(0, ROOT + "/hover_pkgs")
sys.path.insert(0, ROOT + "/src/hover_next_inference")


def hovernext(name):
    def fn():
        import shutil

        import numpy as np

        work = ROOT + "/tmp/hovernext_smoke_" + name
        shutil.rmtree(work, ignore_errors=True)
        os.makedirs(work)
        np.save(work + "/img.npy", smoke_lib.random_image())
        os.chdir(ROOT + "/src/hover_next_inference")
        sys.argv = [
            "main.py", "--input", work + "/img.npy", "--output_root", work + "/out", "--cp", name,
            "--tta", "1", "--inf_workers", "0", "--pp_workers", "2", "--pp_tiling", "1", "--batch_size", "8",
        ]
        try:
            runpy.run_path(ROOT + "/src/hover_next_inference/main.py", run_name="__main__")
        except SystemExit as exc:
            if exc.code not in (0, None):
                raise
        shutil.rmtree(work, ignore_errors=True)

    return fn


if __name__ == "__main__":
    for name in ("pannuke_convnextv2_tiny_1", "lizard_convnextv2_tiny"):
        smoke_lib.run("hovernext_" + name, hovernext(name))
