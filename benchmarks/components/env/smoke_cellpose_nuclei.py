import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import smoke_lib


def nuclei():
    import cellpose
    from cellpose import models

    model = models.CellposeModel(gpu=True, model_type="nuclei")
    masks = model.eval(smoke_lib.random_image(), diameter=None, channels=[0, 0])[0]
    return {"cellpose_version": getattr(cellpose, "__version__", "unknown"), "n_objects": int(masks.max())}


if __name__ == "__main__":
    smoke_lib.run("cellpose3_nuclei", nuclei)
