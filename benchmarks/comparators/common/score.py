import json
import numpy as np


def landmark_error(mapped_um, image_um):
    d = np.hypot(*(np.asarray(mapped_um, float) - np.asarray(image_um, float)).T)
    return {"n": int(len(d)), "median_um": float(np.median(d)), "p90_um": float(np.percentile(d, 90)), "max_um": float(d.max()), "per_point_um": [round(float(x), 3) for x in d]}


def distance_error(mapped_um, handmade_um):
    d = np.hypot(*(np.asarray(mapped_um, float) - np.asarray(handmade_um, float)).T)
    return {"n": int(len(d)), "median_um": float(np.median(d)), "p90_um": float(np.percentile(d, 90)), "max_um": float(d.max())}


def load_inputs(path):
    return json.load(open(path))
