import sys

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import smoke_lib


def check(name):
    def fn():
        from csbdeep.utils import normalize
        from stardist.models import StarDist2D

        model = StarDist2D.from_pretrained(name)
        image = smoke_lib.random_image()
        labels, details = model.predict_instances(normalize(image if name.endswith("he") else image[..., 0]))
        return {"n_objects": int(labels.max()), "shape": list(labels.shape)}

    return fn


if __name__ == "__main__":
    import tensorflow as tf

    print("TF_GPUS", tf.config.list_physical_devices("GPU"), tf.__version__, flush=True)
    for name in ("2D_versatile_he", "2D_versatile_fluo"):
        smoke_lib.run("stardist_" + name, check(name), framework="tf")
