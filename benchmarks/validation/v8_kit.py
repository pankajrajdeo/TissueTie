import argparse
import csv
import json
import os
import shutil
import sys
import zipfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import v8_geom as G

ANNOTATE = os.path.join(HERE, "v8_annotate")
READERS = ("reader_1", "reader_2")
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
DEFAULT_OUT = os.path.join(ROOT, "local_data", "landmarks")


def order_for(reader, fields):
    practice = [f for f in fields if f["practice"]]
    main = [f for f in fields if not f["practice"]]
    rng = np.random.default_rng(G.h64(reader, G.EXPERIMENT, "order"))
    perm = rng.permutation(len(main))
    return practice + [main[i] for i in perm]


def fields_js(reader, ordered):
    return "window.V8_FIELDS = " + json.dumps({"reader": reader, "fields": ordered}, separators=(",", ":")) + ";\n"


def build_kit(reader, fields, crops_dir, dest):
    kit = os.path.join(dest, f"kit_{reader}")
    if os.path.isdir(kit):
        shutil.rmtree(kit)
    os.makedirs(os.path.join(kit, "crops"))
    ordered = order_for(reader, fields)
    for f in ordered:
        for name in (f["dapi"]["file"], f["he"]["file"]):
            shutil.copyfile(os.path.join(crops_dir, os.path.basename(name)), os.path.join(kit, name))
    shutil.copyfile(os.path.join(ANNOTATE, "index.html"), os.path.join(kit, "index.html"))
    shutil.copyfile(os.path.join(ANNOTATE, "READER_INSTRUCTIONS.md"), os.path.join(kit, "READER_INSTRUCTIONS.md"))
    with open(os.path.join(kit, f"fields_{reader}.js"), "w") as fh:
        fh.write(fields_js(reader, ordered))
    with open(os.path.join(dest, f"V8_order_{reader}.tsv"), "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(["position", "field_id", "practice"])
        for i, f in enumerate(ordered, 1):
            w.writerow([i, f["id"], int(f["practice"])])
    archive = kit + ".zip"
    if os.path.exists(archive):
        os.remove(archive)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for base, _, names in sorted(os.walk(kit)):
            for n in sorted(names):
                p = os.path.join(base, n)
                z.write(p, os.path.relpath(p, os.path.dirname(kit)))
    return kit, archive, len(ordered)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extracted", default=os.path.join(DEFAULT_OUT, "out"))
    ap.add_argument("--dest", default=DEFAULT_OUT)
    a = ap.parse_args()
    fields = json.load(open(os.path.join(a.extracted, "V8_public_fields.json")))
    crops = os.path.join(a.extracted, "crops")
    for r in READERS:
        kit, archive, n = build_kit(r, fields, crops, a.dest)
        print(r, n, kit, archive, os.path.getsize(archive))


if __name__ == "__main__":
    main()
