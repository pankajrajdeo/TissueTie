#!/usr/bin/env python3
import csv
import struct
import sys

sys.path.insert(0, sys.argv[1])
import fetch

COLS = ["id", "set", "source_url", "member_path", "bytes_on_disk", "bytes_transferred", "checksum", "licence", "used_for", "truth",
        "priority", "running_total_gb"]
WANT = ["nucleus_boundaries.parquet", "cells.parquet", "experiment.xenium"]
MORPH = ["morphology_focus.ome.tif", "morphology_focus_0000.ome.tif"]


def names(url, budget):
    tail, total, tail_start = fetch.tail_bytes(url, fetch.TAIL, budget)
    i = tail.rfind(b"PK\x05\x06")
    _, _, _, _, n_total, cd_size, cd_off, _ = struct.unpack_from("<4sHHHHIIH", tail, i)
    if 0xFFFFFFFF in (cd_size, cd_off) or n_total == 0xFFFF:
        z64_off = struct.unpack_from("<Q", tail, i - 20 + 8)[0]
        if z64_off >= tail_start:
            rec = tail[z64_off - tail_start:z64_off - tail_start + 56]
        else:
            rec, _ = fetch.ranged_bytes(url, z64_off, 56, budget)
        n_total, cd_size, cd_off = struct.unpack_from("<QQQ", rec, 32)
    if cd_off >= tail_start and cd_off + cd_size <= tail_start + len(tail):
        cd = tail[cd_off - tail_start:cd_off - tail_start + cd_size]
    else:
        cd, _ = fetch.ranged_bytes(url, cd_off, cd_size, budget)
    out, pos = [], 0
    while pos + 46 <= len(cd):
        f = struct.unpack_from("<4s6H3I5H2I", cd, pos)
        nlen, elen, clen = f[10], f[11], f[12]
        out.append(cd[pos + 46:pos + 46 + nlen].decode("utf-8"))
        pos += 46 + nlen + elen + clen
    return out, total


def pick(all_names, base):
    hits = [n for n in all_names if n.split("/")[-1] == base]
    return sorted(hits, key=lambda n: n.count("/"))[0] if hits else None


def main():
    sections = list(csv.DictReader(open(sys.argv[2]), delimiter="\t"))
    ev, keep, notes = [], [], []
    rid = 0
    for s in sections:
        pre = s["url_prefix"] + "/" + s["identifier"]
        budget = fetch.Budget(64 * 1024 * 1024)
        whole = []
        for suffix, use in (("_he_image.ome.tif", "H&E"), ("_he_imagealignment.csv", "vendor Explorer alignment as shipped")):
            try:
                _, total, _ = fetch.tail_bytes(pre + suffix, 1, budget)
                whole.append((pre + suffix, total, use))
            except Exception as e:
                notes.append((s["section"], suffix, "refused or missing: %r" % (e,)))
        zurl = pre + "_outs.zip"
        try:
            all_names, ztotal = names(zurl, budget)
        except Exception as e:
            notes.append((s["section"], "_outs.zip", "refused or missing: %r" % (e,)))
            all_names, ztotal = [], 0
        members = []
        chosen = [pick(all_names, b) for b in WANT]
        morph = pick(all_names, MORPH[0]) or pick(all_names, MORPH[1])
        for m in [morph] + chosen:
            if m is None:
                notes.append((s["section"], "member", "not in the zip"))
                continue
            info = fetch.find_member(zurl, m, fetch.Budget(64 * 1024 * 1024))
            members.append((m, info))
        for url, total, use in whole:
            rid += 1
            ev.append([rid, s["section"], url, "", total, total, "none published; SHA-256 at fetch", "not yet checked", use, "no", 1, ""])
        for m, info in members:
            rid += 1
            ev.append([rid, s["section"], zurl, m, info["usize"], info["csize"], "crc32:%08x (zip central directory)" % info["crc"],
                       "not yet checked", "bundle member", "no", 1, ""])
        if s["keep_full_release"] == "yes":
            for url, total, use in whole + [(zurl, ztotal, "whole output bundle, kept for the lung corpus")]:
                keep.append([len(keep) + 1, s["identifier"], url, "", total, total, "none published; SHA-256 at fetch", "not yet checked", use,
                             "no", 1, ""])
        notes.append((s["section"], "zip_bytes", str(ztotal)))
        notes.append((s["section"], "zip_entries", str(len(all_names))))
    for path, rows in ((sys.argv[3], ev), (sys.argv[4], keep)):
        tot = 0
        with open(path, "w", newline="") as f:
            w = csv.writer(f, delimiter="\t", lineterminator="\n")
            w.writerow(COLS)
            for r in rows:
                tot += int(r[4])
                r[11] = "%.3f" % (tot / 1e9)
                w.writerow(r)
    with open(sys.argv[5], "w") as f:
        for n in notes:
            f.write("\t".join(n) + "\n")


main()
