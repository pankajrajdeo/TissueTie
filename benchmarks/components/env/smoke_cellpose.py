import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import smoke_lib


def cellpose_model(name):
    def fn():
        from cellpose import models

        model = models.CellposeModel(gpu=True, pretrained_model=name)
        masks, flows, styles = model.eval(smoke_lib.random_image())[:3]
        return {"n_objects": int(masks.max())}

    return fn


if __name__ == "__main__":
    for name in ("cpsam",):
        smoke_lib.run("cellpose_" + name, cellpose_model(name))
