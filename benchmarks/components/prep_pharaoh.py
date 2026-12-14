import json, os, sys
import numpy as np
import tifffile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import sections as S


def main(ds, s):
    wd = S.workdir(ds, s)
    prep = C.load_json(wd + "/prep.json")
    u = prep["dapi_um_per_px"]
    out = wd + "/pharaoh_in"
    os.makedirs(out, exist_ok=True)
    d = np.load(wd + "/dapi.npy").astype(np.uint16)
    tifffile.imwrite(out + "/dapi.ome.tif", d, ome=True, metadata={"axes": "YX", "PhysicalSizeX": u, "PhysicalSizeY": u, "PhysicalSizeXUnit": "µm", "PhysicalSizeYUnit": "µm"}, tile=(512, 512), compression="zlib")
    rgb, um = C.read_he(ds, S.slide_of(ds, s), u)
    tifffile.imwrite(out + "/he.ome.tif", rgb, ome=True, photometric="rgb", metadata={"axes": "YXS", "PhysicalSizeX": um, "PhysicalSizeY": um, "PhysicalSizeXUnit": "µm", "PhysicalSizeYUnit": "µm"}, tile=(512, 512), compression="zlib")
    json.dump({"dapi_um": u, "he_um": um, "dapi_shape": list(d.shape), "he_shape": list(rgb.shape)}, open(out + "/inputs.json", "w"))
    print(s, u, um, d.shape, rgb.shape)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
