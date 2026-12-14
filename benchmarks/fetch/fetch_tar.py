#!/usr/bin/env python3
import argparse
import csv
import gzip
import hashlib
import json
import os
import posixpath
import re
import shutil
import socket
import sys
import tarfile
import time
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch

KEPT_CAP = 3_000_000_000
FREE_FLOOR = 3_600_000_000_000
KEEP = re.compile(r"(^|/)square_\d+um/spatial/[^/]+$")
FIRST_ID = 197
LICENCE = "CC BY 4.0 per SpatialData datasets page; 10x dataset page not verified from the primary page (bot check, 11 Dec 2026); evaluation only"


class KeptTooLarge(fetch.Permanent):
    pass


class Stream:
    def __init__(self, resp, budget):
        self.resp = resp
        self.budget = budget
        self.sha = hashlib.sha256()
        self.n = 0

    def read(self, n=-1):
        if n is None or n < 0:
            n = fetch.CHUNK
        try:
            b = self.resp.read(n)
        except (socket.timeout, ConnectionError, TimeoutError, OSError) as e:
            raise fetch.Transient("read: %s" % e)
        self.budget.add(len(b))
        self.sha.update(b)
        self.n += len(b)
        return b

    def close(self):
        self.resp.close()


def safe_name(name):
    if name.startswith("./"):
        name = name[2:]
    norm = posixpath.normpath(name)
    if norm.startswith("/") or norm == ".." or norm.startswith("../"):
        raise fetch.Permanent("unsafe member path: %s" % name)
    return norm


def stream_archive(url, expected, tmp, counted, budget):
    resp = fetch.open_range(url, "bytes=0-")
    first, last, total = fetch.parse_content_range(resp.headers.get("Content-Range"))
    if first != 0 or total != expected or last + 1 != expected:
        resp.close()
        raise fetch.Permanent("server reports %s-%s/%s, expected 0-%d/%d" % (first, last, total, expected - 1, expected))
    stream = Stream(resp, budget)
    members = []
    kept = []
    kept_bytes = 0
    try:
        gz = gzip.GzipFile(fileobj=stream, mode="rb")
        try:
            with tarfile.open(fileobj=gz, mode="r|") as tf:
                for ti in tf:
                    members.append((ti.name, ti.size, ti.type.decode() if isinstance(ti.type, bytes) else str(ti.type)))
                    if not ti.isfile() or not KEEP.search(ti.name):
                        continue
                    kept_bytes += ti.size
                    if kept_bytes > KEPT_CAP:
                        raise KeptTooLarge("kept members would exceed %d bytes" % KEPT_CAP)
                    if counted + kept_bytes > fetch.TOTAL_CAP:
                        raise KeptTooLarge("cumulative %d exceeds %d" % (counted + kept_bytes, fetch.TOTAL_CAP))
                    rel = safe_name(ti.name)
                    path = os.path.join(tmp, rel)
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    h = hashlib.sha256()
                    n = 0
                    src = tf.extractfile(ti)
                    with open(path, "wb") as out:
                        while True:
                            b = src.read(fetch.CHUNK)
                            if not b:
                                break
                            out.write(b)
                            h.update(b)
                            n += len(b)
                    if n != ti.size:
                        raise fetch.Mismatch("member %s: %d bytes read, header says %d" % (ti.name, n, ti.size))
                    kept.append({"path": rel, "bytes": n, "sha256": h.hexdigest()})
            while gz.read(fetch.CHUNK):
                pass
        except (gzip.BadGzipFile, tarfile.TarError, EOFError, zlib.error) as e:
            raise fetch.Mismatch("archive: %s: %s" % (type(e).__name__, e))
        while stream.read(fetch.CHUNK):
            pass
    finally:
        stream.close()
    if stream.n != expected:
        raise fetch.Mismatch("streamed %d bytes, Content-Length %d" % (stream.n, expected))
    return {"archive_sha256": stream.sha.hexdigest(), "archive_bytes": stream.n, "members": members, "kept": kept, "kept_bytes": kept_bytes}


def counted_bytes(root):
    total = 0
    d = os.path.join(root, ".state")
    for fn in os.listdir(d):
        if fn.endswith(".json") and fn.split(".")[0].isdigit():
            try:
                with open(os.path.join(d, fn)) as f:
                    st = json.load(f)
                if st.get("status") in ("ok", "skipped_present"):
                    total += int(st.get("bytes", 0))
            except (OSError, ValueError):
                pass
    return total


def result_path(root, name):
    return os.path.join(root, ".state", "bins_%s.json" % name)


def already_done(root, name):
    try:
        with open(result_path(root, name)) as f:
            st = json.load(f)
    except (OSError, ValueError):
        return False
    return st.get("status") == "ok" and all(os.path.exists(os.path.join(root, "sets", name, k["path"])) and os.path.getsize(os.path.join(root, "sets", name, k["path"])) == k["bytes"] for k in st["kept"])


def run_set(root, name, url, expected):
    fetch.log("start set=%s bytes=%d" % (name, expected))
    if already_done(root, name):
        fetch.log("skip set=%s present" % name)
        return 0
    setdir = os.path.join(root, "sets", name)
    os.makedirs(setdir, exist_ok=True)
    tmp = os.path.join(setdir, ".bins.tmp")
    transferred = 0
    last = ""
    for attempt in range(1, fetch.ATTEMPTS + 1):
        free = shutil.disk_usage(root).free
        if free - KEPT_CAP < FREE_FLOOR:
            reason = "free space %d minus %d would fall below %d" % (free, KEPT_CAP, FREE_FLOOR)
            fetch.log("STOP set=%s %s" % (name, reason))
            write_result(root, name, {"status": "not_attempted", "reason": reason, "set": name, "url": url, "attempts": attempt - 1, "transferred": transferred})
            return 2
        if os.path.exists(tmp):
            shutil.rmtree(tmp)
        os.makedirs(tmp)
        budget = fetch.Budget(expected + fetch.SLACK)
        t0 = time.time()
        try:
            res = stream_archive(url, expected, tmp, counted_bytes(root), budget)
            transferred += budget.used
            for k in res["kept"]:
                dest = os.path.join(setdir, k["path"])
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                os.replace(os.path.join(tmp, k["path"]), dest)
            shutil.rmtree(tmp)
            with open(os.path.join(setdir, "MEMBERS_binned_outputs.txt"), "w") as f:
                for n, s, t in res["members"]:
                    f.write("%d\t%s\t%s\n" % (s, t, n))
            out = {"status": "ok", "set": name, "url": url, "content_length": expected, "archive_bytes": res["archive_bytes"],
                   "archive_sha256": res["archive_sha256"], "gzip_trailer_crc32": "verified", "members_total": len(res["members"]),
                   "kept": res["kept"], "kept_bytes": res["kept_bytes"], "attempts": attempt, "transferred": transferred,
                   "fetch_time": fetch.now(), "seconds": round(time.time() - t0, 1)}
            write_result(root, name, out)
            fetch.log("ok set=%s kept=%d files %d bytes of %d members, streamed %d, attempt %d, %.0fs" % (name, len(res["kept"]), res["kept_bytes"], len(res["members"]), res["archive_bytes"], attempt, time.time() - t0))
            return 0
        except fetch.Mismatch as e:
            transferred += budget.used
            last = "mismatch: %s" % e
            delay = fetch.BACKOFF[min(attempt - 1, len(fetch.BACKOFF) - 1)]
        except (fetch.Transient, fetch.RangeNotHonoured) as e:
            transferred += budget.used
            last = "transient: %s" % e
            delay = getattr(e, "retry_after", None) or fetch.BACKOFF[min(attempt - 1, len(fetch.BACKOFF) - 1)]
        except fetch.Permanent as e:
            transferred += budget.used
            last = "permanent: %s" % e
            shutil.rmtree(tmp, ignore_errors=True)
            fetch.log("FAILED set=%s %s" % (name, last))
            write_result(root, name, {"status": "failed", "reason": last, "set": name, "url": url, "attempts": attempt, "transferred": transferred})
            return 1
        except OSError as e:
            transferred += budget.used
            last = "os: %s" % e
            delay = fetch.BACKOFF[min(attempt - 1, len(fetch.BACKOFF) - 1)]
        fetch.log("retry set=%s %s (streamed %d)" % (name, last, budget.used))
        shutil.rmtree(tmp, ignore_errors=True)
        if attempt < fetch.ATTEMPTS:
            time.sleep(min(delay, 600))
    write_result(root, name, {"status": "failed", "reason": "after %d attempts: %s" % (fetch.ATTEMPTS, last), "set": name, "url": url, "attempts": fetch.ATTEMPTS, "transferred": transferred})
    fetch.log("FAILED set=%s after %d attempts: %s" % (name, fetch.ATTEMPTS, last))
    return 1


def write_result(root, name, obj):
    p = result_path(root, name)
    with open(p + ".tmp", "w") as f:
        json.dump(obj, f, indent=1, sort_keys=True)
    os.replace(p + ".tmp", p)


def load_archives(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def used_for(rel):
    m = re.search(r"(square_\d+um)/spatial/(.+)$", rel)
    return "Visium HD binned output %s spatial file %s: bin positions, scale factors or reference picture needed to place bins on the image" % (m.group(1), m.group(2)) if m else rel


def collect(args):
    root = args.dest
    cols = ["id", "set", "source_url", "member_path", "bytes_on_disk", "bytes_transferred", "checksum", "licence", "used_for", "truth", "priority", "running_total_gb"]
    results = []
    for a in load_archives(args.archives):
        try:
            with open(result_path(root, a["set"])) as f:
                st = json.load(f)
        except (OSError, ValueError):
            continue
        if st.get("status") == "ok":
            results.append(st)
    rows = []
    nid = FIRST_ID
    for st in sorted(results, key=lambda s: s["set"]):
        for k in sorted(st["kept"], key=lambda k: k["path"]):
            rows.append({"id": str(nid), "set": st["set"], "source_url": st["url"], "member_path": k["path"], "bytes_on_disk": str(k["bytes"]),
                         "bytes_transferred": str(k["bytes"]), "checksum": "sha256:%s (tar member, no published checksum; archive gzip CRC32 verified)" % k["sha256"],
                         "licence": LICENCE, "used_for": used_for(k["path"]), "truth": "no", "priority": "1", "running_total_gb": ""})
            state = {"id": str(nid), "set": st["set"], "path": os.path.join("sets", st["set"], k["path"]), "bytes": k["bytes"], "priority": "1", "status": "ok",
                     "sha256": k["sha256"], "verified": "gzip_crc32:archive:verified; tar_header_size:match", "fetch_time": st["fetch_time"], "attempts": st["attempts"], "source_bytes_read": 0}
            sp = os.path.join(root, ".state", "%d.json" % nid)
            with open(sp, "w") as f:
                json.dump(state, f, indent=1, sort_keys=True)
            nid += 1
    out = os.path.join(args.manifest_out)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(root, "binned_archives.tsv"), "w", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["set", "content_length", "streamed_bytes_final_attempt", "transferred_bytes_all_attempts", "archive_sha256", "members_total", "kept_files", "kept_bytes", "attempts", "fetch_time"])
        for st in sorted(results, key=lambda s: s["set"]):
            w.writerow([st["set"], st["content_length"], st["archive_bytes"], st["transferred"], st["archive_sha256"], st["members_total"], len(st["kept"]), st["kept_bytes"], st["attempts"], st["fetch_time"]])
    fetch.log("collect rows=%d sets=%d" % (len(rows), len(results)))
    return 0


def merge(rows_path, manifest_path):
    with open(manifest_path, newline="") as f:
        existing = {r["id"] for r in csv.DictReader(f, delimiter="\t")}
        f.seek(0)
        cols = next(csv.reader(f, delimiter="\t"))
    with open(rows_path, newline="") as f:
        new = [r for r in csv.DictReader(f, delimiter="\t") if r["id"] not in existing]
    with open(manifest_path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter="\t", lineterminator="\n")
        w.writerows(new)
    return len(new)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--archives", required=True)
    p.add_argument("--dest", required=True)
    p.add_argument("--index", type=int)
    p.add_argument("--collect", action="store_true")
    p.add_argument("--manifest-out")
    p.add_argument("--merge-into")
    args = p.parse_args(argv)
    if args.collect:
        if not args.manifest_out:
            p.error("--collect needs --manifest-out")
        rc = collect(args)
        if args.merge_into:
            fetch.log("merged %d rows into %s" % (merge(args.manifest_out, args.merge_into), args.merge_into))
        return rc
    rows = load_archives(args.archives)
    if args.index is None:
        p.error("--index is required (1-based row of the archives table)")
    a = rows[args.index - 1]
    return run_set(args.dest, a["set"], a["source_url"], int(a["bytes"]))


if __name__ == "__main__":
    sys.exit(main())
