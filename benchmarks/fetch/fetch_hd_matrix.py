#!/usr/bin/env python3
import argparse
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch
import fetch_tar

KEEP = re.compile(r"(^|/)square_(002|008)um/filtered_feature_bc_matrix\.h5$")
FIRST_ID = 293
NAMES = ("KEEP", "FIRST_ID", "result_path")


def result_path(root, name):
    return os.path.join(root, ".state", "matrix_%s.json" % name)


def configure():
    saved = {n: getattr(fetch_tar, n) for n in NAMES}
    for n in NAMES:
        setattr(fetch_tar, n, globals()[n])
    return saved


def restore(saved):
    for n, v in saved.items():
        setattr(fetch_tar, n, v)


def collect(args):
    cols = ["id", "set", "source_url", "member_path", "bytes_on_disk", "bytes_transferred", "checksum", "licence", "used_for", "truth", "priority", "running_total_gb"]
    results = []
    for a in fetch_tar.load_archives(args.archives):
        try:
            with open(fetch_tar.result_path(args.dest, a["set"])) as f:
                st = json.load(f)
        except (OSError, ValueError):
            continue
        if st.get("status") == "ok":
            results.append(st)
    rows, nid = [], fetch_tar.FIRST_ID
    for st in sorted(results, key=lambda s: s["set"]):
        for k in sorted(st["kept"], key=lambda k: k["path"]):
            rows.append({"id": str(nid), "set": st["set"], "source_url": st["url"], "member_path": k["path"], "bytes_on_disk": str(k["bytes"]),
                         "bytes_transferred": str(k["bytes"]), "checksum": "sha256:%s (tar member, no published checksum; archive gzip CRC32 verified)" % k["sha256"],
                         "licence": fetch_tar.LICENCE, "used_for": "Visium HD filtered feature matrix of the %s bins: total counts per bin make the layer's own image" % re.search(r"square_(\d+)um", k["path"]).group(1),
                         "truth": "no", "priority": "1", "running_total_gb": ""})
            state = {"id": str(nid), "set": st["set"], "path": os.path.join("sets", st["set"], k["path"]), "bytes": k["bytes"], "priority": "1", "status": "ok",
                     "sha256": k["sha256"], "verified": "gzip_crc32:archive:verified; tar_header_size:match", "fetch_time": st["fetch_time"], "attempts": st["attempts"], "source_bytes_read": 0}
            with open(os.path.join(args.dest, ".state", "%d.json" % nid), "w") as f:
                json.dump(state, f, indent=1, sort_keys=True)
            nid += 1
    with open(args.manifest_out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    fetch.log("collect rows=%d sets=%d" % (len(rows), len(results)))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--archives", required=True)
    p.add_argument("--dest", required=True)
    p.add_argument("--index", type=int)
    p.add_argument("--collect", action="store_true")
    p.add_argument("--manifest-out")
    p.add_argument("--merge-into")
    args = p.parse_args(argv)
    configure()
    if args.collect:
        if not args.manifest_out:
            p.error("--collect needs --manifest-out")
        rc = collect(args)
        if args.merge_into:
            fetch.log("merged %d rows into %s" % (fetch_tar.merge(args.manifest_out, args.merge_into), args.merge_into))
        return rc
    if args.index is None:
        p.error("--index is required (1-based row of the archives table)")
    row = fetch_tar.load_archives(args.archives)[args.index - 1]
    return fetch_tar.run_set(args.dest, row["set"], row["source_url"], int(row["bytes"]))


if __name__ == "__main__":
    sys.exit(main())
