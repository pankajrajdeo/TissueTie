import json
import sys
import tarfile
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import tifffile
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
ROOT = Path("<benchmark_archive>/sets")
OUT = Path("<work>/io_checks/out")
OUT.mkdir(parents=True, exist_ok=True)


def describe(v, depth=0):
    if isinstance(v, dict):
        return {k: describe(x, depth + 1) for k, x in v.items()}
    if isinstance(v, list):
        return [f"list[{len(v)}]", describe(v[0], depth + 1) if v else None]
    if isinstance(v, str):
        return f"str[{len(v)}] {v[:40]!r}" if len(v) > 60 else v
    return v


def tif_info(path):
    with tifffile.TiffFile(path) as tif:
        page = tif.pages.first
        out = {"pages": len(tif.pages), "shape": list(page.shape), "axes": page.axes, "dtype": str(page.dtype),
               "is_ome": tif.is_ome, "levels": len(tif.series[0].levels) if tif.series else None}
        for t in ("XResolution", "YResolution", "ResolutionUnit"):
            tag = page.tags.get(t)
            out[t] = None if tag is None else (list(tag.value) if isinstance(tag.value, tuple) else str(tag.value))
        out["description_head"] = (page.description or "")[:300]
        if tif.is_ome and tif.ome_metadata:
            for el in ET.fromstring(tif.ome_metadata).iter():
                if el.tag.endswith("Pixels"):
                    out["ome"] = {k: el.get(k) for k in ("PhysicalSizeX", "PhysicalSizeY", "PhysicalSizeXUnit", "SizeX", "SizeY")}
        return out


res = {}
for name in sys.argv[1:]:
    d = ROOT / name
    r = {}
    for j in d.glob("*alignment_file.json"):
        doc = json.loads(j.read_text())
        r["alignment_json"] = describe(doc)
        r["transform"] = doc.get("transform")
        r["fiducial_n"] = len(doc.get("fiducial") or [])
    for b in d.glob("*.btf"):
        r["btf"] = tif_info(b)
    for t in d.glob("*spatial.tar.gz"):
        with tarfile.open(t) as tar:
            r["tar_members"] = [m.name for m in tar.getmembers()]
            for m in tar.getmembers():
                if m.name.endswith("tissue_hires_image.png") or m.name.endswith("tissue_lowres_image.png"):
                    with Image.open(tar.extractfile(m)) as im:
                        r[m.name] = list(im.size)
                if m.name.endswith("cytassist_image.tiff"):
                    tmp = OUT / f"{name}_cytassist.tiff"
                    tmp.write_bytes(tar.extractfile(m).read())
                    r[m.name] = tif_info(tmp)
                    tmp.unlink()
    res[name] = r
    print(name, json.dumps(r, indent=1)[:6000], flush=True)
(OUT / "hd_inspect.json").write_text(json.dumps(res, indent=1))
