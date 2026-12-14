import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import smoke_lib


def instanseg_model(name):
    def fn():
        from instanseg import InstanSeg

        model = InstanSeg(name, verbosity=0)
        image = smoke_lib.random_image()
        labels = model.eval_small_image(image, 0.5)[0]
        return {"n_objects": int(labels.max()), "shape": list(labels.shape)}

    return fn


if __name__ == "__main__":
    for name in ("brightfield_nuclei", "fluorescence_nuclei_and_cells"):
        smoke_lib.run("instanseg_" + name, instanseg_model(name))
