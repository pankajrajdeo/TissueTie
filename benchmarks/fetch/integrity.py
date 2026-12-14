#!/usr/bin/env python3
import argparse
import csv
import gzip
import json
import os
import re
import sys
import tarfile
import time
import zipfile


def check_tiff(path):
    import tifffile
    with tifffile.TiffFile(path) as tf:
        page = tf.pages[0]
        res = {}
        for name in ("XResolution", "YResolution", "ResolutionUnit"):
            tag = page.tags.get(name)
            if tag is not None:
                v = tag.value
                res[name] = list(v) if isinstance(v, tuple) else str(v)
        ome = {}
        if tf.is_ome:
            text = tf.ome_metadata or ""
            for key in ("PhysicalSizeX", "PhysicalSizeXUnit", "PhysicalSizeY", "PhysicalSizeYUnit"):
                m = re.search(r'%s="([^"]+)"' % key, text)
                if m:
                    ome[key] = m.group(1)
        return {"kind": "tiff", "pages": len(tf.pages), "shape": list(page.shape), "dtype": str(page.dtype), "tags": res, "ome": ome, "bigtiff": tf.is_bigtiff}


def check_parquet(path):
    import pyarrow.parquet as pq
    md = pq.ParquetFile(path).metadata
    return {"kind": "parquet", "rows": md.num_rows, "row_groups": md.num_row_groups, "columns": md.num_columns}


def check_csv(path):
    opener = gzip.open if path.endswith(".gz") else open
    rows = 0
    width = None
    with opener(path, "rt", newline="") as f:
        csv.field_size_limit(1 << 30)
        for row in csv.reader(f):
            if width is None:
                width = len(row)
            elif len(row) != width:
                raise ValueError("row %d has %d fields, header has %d" % (rows, len(row), width))
            rows += 1
    if rows == 0:
        raise ValueError("empty")
    return {"kind": "csv", "rows": rows, "columns": width}


def check_json(path):
    with open(path) as f:
        obj = json.load(f)
    return {"kind": "json", "type": type(obj).__name__}


def check_zip(path):
    size = os.path.getsize(path)
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        for i in infos:
            if i.header_offset >= size:
                raise ValueError("entry offset beyond file: %s" % i.filename)
    return {"kind": "zip", "entries": len(infos)}


def check_targz(path):
    n = 0
    with tarfile.open(path, "r:gz") as t:
        for _ in t:
            n += 1
    return {"kind": "tar.gz", "entries": n}


def check_czi(path):
    with open(path, "rb") as f:
        head = f.read(16)
    if not head.startswith(b"ZISRAWFILE"):
        raise ValueError("no ZISRAWFILE header")
    return {"kind": "czi", "header": "ZISRAWFILE"}


def check_hdf5(path):
    with open(path, "rb") as f:
        head = f.read(8)
    if head != b"\x89HDF\r\n\x1a\n":
        raise ValueError("no HDF5 signature")
    return {"kind": "hdf5", "signature": "ok", "bytes": os.path.getsize(path)}


def checker(name):
    if name.endswith(".h5"):
        return check_hdf5
    if name.endswith((".tif", ".tiff", ".btf")):
        return check_tiff
    if name.endswith(".parquet"):
        return check_parquet
    if name.endswith((".csv", ".csv.gz")):
        return check_csv
    if name.endswith((".json", ".xenium")):
        return check_json
    if name.endswith(".zip"):
        return check_zip
    if name.endswith(".tar.gz"):
        return check_targz
    if name.endswith(".czi"):
        return check_czi
    return None


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--dest", required=True)
    args = p.parse_args(argv)
    state_dir = os.path.join(args.dest, ".state")
    files = sorted(os.listdir(state_dir), key=lambda n: int(n.split(".")[0]) if n.split(".")[0].isdigit() else 0)
    failed = 0
    for fn in files:
        if not fn.endswith(".json") or not fn.split(".")[0].isdigit():
            continue
        sp = os.path.join(state_dir, fn)
        with open(sp) as f:
            st = json.load(f)
        if st.get("status") not in ("ok", "skipped_present"):
            continue
        path = os.path.join(args.dest, st["path"])
        fn_check = checker(path)
        t0 = time.time()
        if fn_check is None:
            st["integrity"] = "not_checked: no checker for this type"
        elif not os.path.exists(path):
            st["integrity"] = "FAILED: file missing"
            failed += 1
        else:
            try:
                st["integrity"] = "ok " + json.dumps(fn_check(path), sort_keys=True)
            except Exception as e:
                st["integrity"] = "FAILED: %s: %s" % (type(e).__name__, str(e)[:300])
                failed += 1
        with open(sp + ".tmp", "w") as f:
            json.dump(st, f, indent=1, sort_keys=True)
        os.replace(sp + ".tmp", sp)
        print("%s id=%s %s %.1fs %s" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), st["id"], st["path"], time.time() - t0, st["integrity"][:200]), flush=True)
    print("integrity done failed=%d" % failed, flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
