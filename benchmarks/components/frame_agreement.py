import os, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import sections as S
import refine as R
from score_frames import histoalign_frame, pharaoh_frame


def main(out):
    rows = ["dataset\tsection\tvariant\tcentre_um\tcorner_max_um\tbasis"]
    for ds, s in S.tasks():
        if ds != "GSE250346":
            continue
        smp = R.Sample(ds, s)
        p = C.load_json(smp.wd + "/prep.json")
        ext = (p["dapi_shape_hw"][1] * p["dapi_um_per_px"], p["dapi_shape_hw"][0] * p["dapi_um_per_px"])
        pts = np.array([[ext[0] / 2, ext[1] / 2], [0, 0], [ext[0], 0], [0, ext[1]], [ext[0], ext[1]]])
        for v in ("histoalign", "histoalign_no_refinement", "pharaoh"):
            h = pharaoh_frame(smp) if v == "pharaoh" else histoalign_frame(smp, v)
            if h is None:
                continue
            d = np.linalg.norm(C.apply(h, pts) - C.apply(smp.T0, pts), axis=1)
            rows.append("%s\t%s\t%s\t%.3f\t%.3f\tdistance between the variant's frame and the adopted frame at the Xenium centre and corners" % (ds, s, v, d[0], d[1:].max()))
    open(out, "w").write("\n".join(rows) + "\n")
    print("\n".join(rows))


if __name__ == "__main__":
    main(sys.argv[1])
