import csv
import statistics as st
import sys

import numpy as np

SECTIONS = ["colon_cancer", "mouse_femur_edta", "kidney_normal", "lung_5k"]


def q(v, a):
    v = sorted(v)
    return v[int(a * (len(v) - 1))]


def main(folder):
    w = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    w.writerow(["section", "window_set", "windows", "layer_nuclei_per_window_median", "he_detections_per_window_median", "he_per_layer_ratio_median", "he_per_layer_ratio_q10", "he_per_layer_ratio_q90",
                "share_median", "displaced_copy_share_median"])
    for s in SECTIONS:
        z = np.load(f"{folder}/{s}_seg_consensus.npz", allow_pickle=True)
        he = {i: len(c) for i, c in zip(z["ids"], z["cents"])}
        rows = [x for x in csv.DictReader(open(f"{folder}/{s}_windows.tsv"), delimiter="\t") if x["label"] == "10x shipped"]
        for name, sel in (("all scored windows", rows), ("windows read", [x for x in rows if x["read"] == "True"])):
            lay, hen, ratio = [], [], []
            for x in sel:
                sh, p = float(x["share"]), int(x["pairs"])
                if sh <= 0:
                    continue
                n = p / sh
                lay.append(n)
                hen.append(he[x["window_id"]])
                ratio.append(he[x["window_id"]] / n)
            w.writerow([s, name, len(sel), round(st.median(lay), 1), round(st.median(hen), 1), round(st.median(ratio), 3), round(q(ratio, 0.1), 3), round(q(ratio, 0.9), 3),
                        round(st.median(float(x["share"]) for x in sel), 4), round(st.median(float(x["null_share"]) for x in sel), 4)])


if __name__ == "__main__":
    main(sys.argv[1])
