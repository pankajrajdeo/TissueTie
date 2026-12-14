#!/usr/bin/env python3
import argparse
import csv
import hashlib
import json
import os
import random
import re
import shutil
import socket
import struct
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib

USER_AGENT = "benchmark-fetch/1.0"
CHUNK = 4 * 1024 * 1024
TAIL = 262144
CD_CAP = 24 * 1024 * 1024
SLACK = 32 * 1024 * 1024
ATTEMPTS = 5
BACKOFF = (15, 45, 120, 300)
HOST_LIMIT = 3
TOTAL_LIMIT = 6
FREE_FLOOR = 3_500_000_000_000
SCRATCH_RESERVE = 100_000_000_000
TOTAL_CAP = 400_000_000_000
TIMEOUT = 90


class Permanent(Exception):
    pass


class Transient(Exception):
    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after


class RangeNotHonoured(Permanent):
    pass


class BudgetExceeded(Permanent):
    pass


class Mismatch(Exception):
    pass


class Budget:
    def __init__(self, cap):
        self.cap = cap
        self.used = 0

    def add(self, n):
        self.used += n
        if self.used > self.cap:
            raise BudgetExceeded("read %d bytes, cap %d" % (self.used, self.cap))


def parse_content_range(value):
    m = re.match(r"bytes (\d+)-(\d+)/(\d+|\*)$", value or "")
    if not m:
        raise Permanent("no usable Content-Range: %r" % value)
    total = None if m.group(3) == "*" else int(m.group(3))
    return int(m.group(1)), int(m.group(2)), total


def open_range(url, range_value, timeout=TIMEOUT):
    req = urllib.request.Request(url, headers={"Range": range_value, "User-Agent": USER_AGENT, "Accept-Encoding": "identity"})
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        code = e.code
        retry_after = e.headers.get("Retry-After") if e.headers else None
        e.close()
        if code in (429, 500, 502, 503, 504):
            ra = int(retry_after) if retry_after and retry_after.isdigit() else None
            raise Transient("HTTP %d" % code, ra)
        raise Permanent("HTTP %d" % code)
    except (urllib.error.URLError, socket.timeout, ConnectionError, TimeoutError) as e:
        raise Transient("connection: %s" % e)
    if resp.status != 206:
        status = resp.status
        resp.close()
        raise RangeNotHonoured("HTTP %d on a ranged request (%s)" % (status, range_value))
    return resp


def read_all(resp, budget):
    parts = []
    try:
        while True:
            b = resp.read(CHUNK)
            if not b:
                break
            budget.add(len(b))
            parts.append(b)
    except (socket.timeout, ConnectionError, TimeoutError, OSError) as e:
        raise Transient("read: %s" % e)
    finally:
        resp.close()
    return b"".join(parts)


def ranged_bytes(url, start, length, budget):
    resp = open_range(url, "bytes=%d-%d" % (start, start + length - 1))
    first, last, total = parse_content_range(resp.headers.get("Content-Range"))
    if first != start:
        resp.close()
        raise Permanent("Content-Range starts at %d, asked %d" % (first, start))
    data = read_all(resp, budget)
    if len(data) != last - first + 1:
        raise Transient("short ranged read")
    return data, total


def tail_bytes(url, n, budget):
    resp = open_range(url, "bytes=-%d" % n)
    first, last, total = parse_content_range(resp.headers.get("Content-Range"))
    data = read_all(resp, budget)
    if len(data) != last - first + 1:
        raise Transient("short ranged read")
    return data, total, first


def zip64_values(extra, need):
    pos = 0
    while pos + 4 <= len(extra):
        hid, size = struct.unpack_from("<HH", extra, pos)
        if hid == 1:
            n = size // 8
            return list(struct.unpack_from("<%dQ" % n, extra, pos + 4))[:need]
        pos += 4 + size
    return []


def find_member(url, member, budget):
    tail, total, tail_start = tail_bytes(url, TAIL, budget)
    i = tail.rfind(b"PK\x05\x06")
    if i < 0 or i + 22 > len(tail):
        raise Permanent("no end-of-central-directory record in the last %d bytes" % len(tail))
    _, _, _, n_disk, n_total, cd_size, cd_off, _ = struct.unpack_from("<4sHHHHIIH", tail, i)
    if 0xFFFFFFFF in (cd_size, cd_off) or n_total == 0xFFFF:
        if i < 20 or tail[i - 20:i - 16] != b"PK\x06\x07":
            raise Permanent("zip64 locator missing")
        z64_off = struct.unpack_from("<Q", tail, i - 20 + 8)[0]
        if z64_off >= tail_start:
            rec = tail[z64_off - tail_start:z64_off - tail_start + 56]
        else:
            rec, _ = ranged_bytes(url, z64_off, 56, budget)
        if rec[:4] != b"PK\x06\x06":
            raise Permanent("zip64 end record not found")
        n_total, cd_size, cd_off = struct.unpack_from("<QQQ", rec, 32)
    if cd_size > CD_CAP:
        raise Permanent("central directory is %d bytes, cap %d" % (cd_size, CD_CAP))
    if cd_off >= tail_start and cd_off + cd_size <= tail_start + len(tail):
        cd = tail[cd_off - tail_start:cd_off - tail_start + cd_size]
    else:
        cd, _ = ranged_bytes(url, cd_off, cd_size, budget)
    pos = 0
    wanted = member.encode("utf-8")
    while pos + 46 <= len(cd):
        (sig, _, _, flags, method, _, _, crc, csize, usize, nlen, elen, clen, _, _, _, lho) = struct.unpack_from("<4s6H3I5H2I", cd, pos)
        if sig != b"PK\x01\x02":
            raise Permanent("corrupt central directory at %d" % pos)
        name = cd[pos + 46:pos + 46 + nlen]
        extra = cd[pos + 46 + nlen:pos + 46 + nlen + elen]
        if name == wanted:
            need = [usize == 0xFFFFFFFF, csize == 0xFFFFFFFF, lho == 0xFFFFFFFF]
            vals = zip64_values(extra, sum(need))
            vi = 0
            if need[0]:
                usize = vals[vi]
                vi += 1
            if need[1]:
                csize = vals[vi]
                vi += 1
            if need[2]:
                lho = vals[vi]
            if flags & 1:
                raise Permanent("member is encrypted")
            return {"method": method, "crc": crc, "csize": csize, "usize": usize, "lho": lho, "zip_bytes": total}
        pos += 46 + nlen + elen + clen
    raise Permanent("member not in the zip: %s" % member)


class Hashes:
    def __init__(self):
        self.sha = hashlib.sha256()
        self.md5 = hashlib.md5()
        self.crc = 0
        self.n = 0

    def update(self, b):
        self.sha.update(b)
        self.md5.update(b)
        self.crc = zlib.crc32(b, self.crc)
        self.n += len(b)


def stream_response(resp, budget, sink):
    try:
        while True:
            b = resp.read(CHUNK)
            if not b:
                break
            budget.add(len(b))
            sink(b)
    except (socket.timeout, ConnectionError, TimeoutError, OSError) as e:
        raise Transient("read: %s" % e)
    finally:
        resp.close()


def fetch_whole(url, partial, size, budget):
    hashes = Hashes()
    have = os.path.getsize(partial) if os.path.exists(partial) else 0
    if have > size:
        os.remove(partial)
        have = 0
    if have:
        with open(partial, "rb") as f:
            while True:
                b = f.read(CHUNK)
                if not b:
                    break
                hashes.update(b)
    if have < size:
        resp = open_range(url, "bytes=%d-" % have)
        first, last, total = parse_content_range(resp.headers.get("Content-Range"))
        if first != have or (total is not None and total != size):
            resp.close()
            raise Permanent("server reports %s-%s/%s, wanted offset %d of %d" % (first, last, total, have, size))
        with open(partial, "ab") as out:
            def sink(b):
                out.write(b)
                hashes.update(b)
            stream_response(resp, budget, sink)
    if hashes.n != size:
        raise Mismatch("size %d, manifest %d" % (hashes.n, size))
    return hashes


def fetch_member(url, member, partial, size, budget):
    info = find_member(url, member, budget)
    if info["usize"] != size:
        raise Permanent("member is %d bytes, manifest %d" % (info["usize"], size))
    head, _ = ranged_bytes(url, info["lho"], 30, budget)
    sig, _, _, _, _, _, _, _, _, nlen, elen = struct.unpack("<4s5H3I2H", head)
    if sig != b"PK\x03\x04":
        raise Permanent("bad local header")
    data_off = info["lho"] + 30 + nlen + elen
    if info["method"] not in (0, 8):
        raise Permanent("unsupported zip method %d" % info["method"])
    hashes = Hashes()
    dec = zlib.decompressobj(-15) if info["method"] == 8 else None
    if os.path.exists(partial):
        os.remove(partial)
    resp = open_range(url, "bytes=%d-%d" % (data_off, data_off + info["csize"] - 1))
    first, last, _ = parse_content_range(resp.headers.get("Content-Range"))
    if first != data_off or last - first + 1 != info["csize"]:
        resp.close()
        raise Permanent("member range mismatch")
    with open(partial, "wb") as out:
        def sink(b):
            raw = dec.decompress(b) if dec else b
            if raw:
                out.write(raw)
                hashes.update(raw)
        stream_response(resp, budget, sink)
        if dec:
            tail = dec.flush()
            if tail:
                out.write(tail)
                hashes.update(tail)
    if hashes.n != size:
        raise Mismatch("inflated %d bytes, manifest %d" % (hashes.n, size))
    if (hashes.crc & 0xFFFFFFFF) != info["crc"]:
        raise Mismatch("crc32 %08x, central directory %08x" % (hashes.crc & 0xFFFFFFFF, info["crc"]))
    return hashes, info


def file_name(row):
    if row["member_path"]:
        return os.path.basename(row["member_path"])
    tail = row["source_url"].rstrip("/").split("/")
    return tail[-2] if tail[-1] == "content" else tail[-1]


def expected_check(row):
    c = row["checksum"]
    m = re.match(r"(md5|crc32):([0-9a-f]+)", c)
    return (m.group(1), m.group(2)) if m else (None, None)


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def log(msg):
    print("%s %s" % (now(), msg), flush=True)


class Plan:
    def __init__(self, rows, root, args):
        self.rows = rows
        self.root = root
        self.args = args
        self.cond = threading.Condition()
        self.pending = sorted(rows, key=lambda r: (int(r["priority"]), int(r["id"])))
        self.active = {}
        self.stop = threading.Event()
        self.stop_reason = None
        self.counted = 0
        self.state_dir = os.path.join(root, ".state")
        os.makedirs(self.state_dir, exist_ok=True)

    def state_path(self, row):
        return os.path.join(self.state_dir, "%s.json" % row["id"])

    def dest(self, row):
        return os.path.join(self.root, "sets", row["set"], file_name(row))

    def write_state(self, row, state):
        tmp = self.state_path(row) + ".tmp"
        with open(tmp, "w") as f:
            json.dump(state, f, indent=1, sort_keys=True)
        os.replace(tmp, self.state_path(row))

    def read_state(self, row):
        try:
            with open(self.state_path(row)) as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def host(self, row):
        return row["source_url"].split("/")[2]

    def next_row(self):
        with self.cond:
            while True:
                if self.stop.is_set():
                    return None
                if not self.pending:
                    return None
                counts = {}
                for r in self.active.values():
                    h = self.host(r)
                    counts[h] = counts.get(h, 0) + 1
                if len(self.active) < self.args.total:
                    for i, r in enumerate(self.pending):
                        if counts.get(self.host(r), 0) < self.args.host_limit:
                            self.pending.pop(i)
                            self.active[r["id"]] = r
                            return r
                self.cond.wait(timeout=30)

    def release(self, row):
        with self.cond:
            self.active.pop(row["id"], None)
            self.cond.notify_all()

    def request_stop(self, reason):
        with self.cond:
            if not self.stop.is_set():
                self.stop_reason = reason
                self.stop.set()
                log("STOP %s" % reason)
            self.cond.notify_all()

    def admit(self, row, size):
        with self.cond:
            reserved = sum(int(r["bytes_on_disk"]) for r in self.active.values())
            free = shutil.disk_usage(self.root).free
            if free - reserved - SCRATCH_RESERVE < FREE_FLOOR:
                return "free space %d minus in-flight %d minus %d would fall below %d" % (free, reserved, SCRATCH_RESERVE, FREE_FLOOR)
            if self.counted + reserved > self.args.total_cap:
                return "cumulative %d plus in-flight %d exceeds %d" % (self.counted, reserved, self.args.total_cap)
        return None

    def count(self, n):
        with self.cond:
            self.counted += n


def present_ok(plan, row, dest):
    size = int(row["bytes_on_disk"])
    if not os.path.exists(dest) or os.path.getsize(dest) != size:
        return None
    st = plan.read_state(row)
    stat = os.stat(dest)
    if st and st.get("status") in ("ok", "skipped_present") and st.get("bytes") == size and st.get("mtime_ns") == stat.st_mtime_ns and st.get("verified"):
        return st
    hashes = Hashes()
    with open(dest, "rb") as f:
        while True:
            b = f.read(CHUNK)
            if not b:
                break
            hashes.update(b)
    kind, value = expected_check(row)
    if kind == "md5" and hashes.md5.hexdigest() != value:
        return None
    if kind == "crc32" and ("%08x" % (hashes.crc & 0xFFFFFFFF)) != value:
        return None
    return {"sha256": hashes.sha.hexdigest(), "verified": verification(row, hashes), "source_bytes_read": 0}


def verification(row, hashes):
    kind, value = expected_check(row)
    if kind == "md5":
        return "md5:%s:match" % value
    if kind == "crc32":
        return "crc32:%s:match" % value
    return "size:%d:match" % hashes.n


def process(plan, row):
    size = int(row["bytes_on_disk"])
    cap = int(row["bytes_transferred"]) + SLACK
    dest = plan.dest(row)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    partial = dest + ".partial"
    rel = os.path.relpath(dest, plan.root)
    base = {"id": row["id"], "set": row["set"], "path": rel, "bytes": size, "priority": row["priority"]}
    skip = present_ok(plan, row, dest)
    if skip:
        st = dict(base, status="skipped_present", sha256=skip["sha256"], verified=skip["verified"], mtime_ns=os.stat(dest).st_mtime_ns,
                  fetch_time=(plan.read_state(row) or {}).get("fetch_time") or now(), attempts=0, source_bytes_read=0)
        plan.write_state(row, st)
        plan.count(size)
        log("skip id=%s %s" % (row["id"], rel))
        return
    last = ""
    kind, value = expected_check(row)
    for attempt in range(1, ATTEMPTS + 1):
        if plan.stop.is_set():
            plan.write_state(row, dict(base, status="not_attempted", reason=plan.stop_reason, attempts=attempt - 1))
            return
        why = plan.admit(row, size)
        if why:
            plan.request_stop(why)
            plan.write_state(row, dict(base, status="not_attempted", reason="stopped: " + why, attempts=attempt - 1))
            return
        budget = Budget(cap)
        t0 = time.time()
        try:
            if row["member_path"]:
                hashes, info = fetch_member(row["source_url"], row["member_path"], partial, size, budget)
                want_crc = value if kind == "crc32" else None
                if want_crc and ("%08x" % info["crc"]) != want_crc:
                    raise Mismatch("central directory crc32 %08x differs from manifest %s" % (info["crc"], want_crc))
            else:
                hashes = fetch_whole(row["source_url"], partial, size, budget)
                if kind == "md5" and hashes.md5.hexdigest() != value:
                    os.remove(partial)
                    raise Mismatch("md5 %s, manifest %s" % (hashes.md5.hexdigest(), value))
            os.replace(partial, dest)
            st = dict(base, status="ok", sha256=hashes.sha.hexdigest(), verified=verification(row, hashes),
                      mtime_ns=os.stat(dest).st_mtime_ns, fetch_time=now(), attempts=attempt, source_bytes_read=budget.used)
            plan.write_state(row, st)
            plan.count(size)
            log("ok id=%s %s bytes=%d read=%d %.1fs attempt=%d" % (row["id"], rel, size, budget.used, time.time() - t0, attempt))
            return
        except Mismatch as e:
            last = "mismatch: %s" % e
            if os.path.exists(partial):
                os.remove(partial)
            log("retry id=%s %s" % (row["id"], last))
            delay = BACKOFF[min(attempt - 1, len(BACKOFF) - 1)]
        except Transient as e:
            last = "transient: %s" % e
            log("retry id=%s %s (read %d)" % (row["id"], last, budget.used))
            delay = e.retry_after or BACKOFF[min(attempt - 1, len(BACKOFF) - 1)]
        except RangeNotHonoured as e:
            last = "range not honoured: %s" % e
            if row["member_path"] and os.path.exists(partial):
                os.remove(partial)
            log("retry id=%s %s" % (row["id"], last))
            delay = BACKOFF[min(attempt - 1, len(BACKOFF) - 1)]
        except Permanent as e:
            last = "permanent: %s" % e
            if row["member_path"] and os.path.exists(partial):
                os.remove(partial)
            log("FAILED id=%s %s" % (row["id"], last))
            plan.write_state(row, dict(base, status="failed", reason=last, attempts=attempt, source_bytes_read=budget.used))
            return
        except OSError as e:
            last = "os: %s" % e
            log("retry id=%s %s" % (row["id"], last))
            delay = BACKOFF[min(attempt - 1, len(BACKOFF) - 1)]
        if attempt < ATTEMPTS:
            time.sleep(min(delay, 600) * random.uniform(0.8, 1.2))
    log("FAILED id=%s after %d attempts: %s" % (row["id"], ATTEMPTS, last))
    plan.write_state(row, dict(base, status="failed", reason="after %d attempts: %s" % (ATTEMPTS, last), attempts=ATTEMPTS))


def worker(plan):
    while True:
        row = plan.next_row()
        if row is None:
            return
        try:
            process(plan, row)
        except Exception as e:
            log("FAILED id=%s unexpected %r" % (row["id"], e))
            plan.write_state(row, {"id": row["id"], "set": row["set"], "status": "failed", "reason": "unexpected: %r" % e,
                                   "path": os.path.relpath(plan.dest(row), plan.root), "bytes": int(row["bytes_on_disk"])})
        finally:
            plan.release(row)


def load_rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def select(rows, args):
    rows = [r for r in rows if not (r["member_path"] and r["source_url"].endswith(".tar.gz"))]
    if args.ids:
        wanted = set(args.ids.split(","))
        rows = [r for r in rows if r["id"] in wanted]
    if args.max_priority:
        rows = [r for r in rows if int(r["priority"]) <= args.max_priority]
    return rows


def run_fetch(args):
    rows = select(load_rows(args.manifest), args)
    root = args.dest
    os.makedirs(os.path.join(root, "sets"), exist_ok=True)
    plan = Plan(rows, root, args)
    free0 = shutil.disk_usage(root).free
    log("start rows=%d free=%d workers=%d host_limit=%d" % (len(rows), free0, args.total, args.host_limit))
    threads = [threading.Thread(target=worker, args=(plan,), daemon=True) for _ in range(args.total)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    states = [plan.read_state(r) for r in rows]
    tally = {}
    for s in states:
        k = (s or {}).get("status", "no_state")
        tally[k] = tally.get(k, 0) + 1
    log("done %s free=%d" % (json.dumps(tally, sort_keys=True), shutil.disk_usage(root).free))
    return 0 if set(tally) <= {"ok", "skipped_present"} else 1


def run_report(args):
    rows = load_rows(args.manifest)
    root = args.dest
    out_rows = []
    sums = []
    plan = Plan(rows, root, args)
    for r in sorted(rows, key=lambda r: int(r["id"])):
        st = plan.read_state(r) or {}
        status = st.get("status", "not_attempted")
        if status == "failed" or status == "not_attempted":
            status = "%s: %s" % (status, st.get("reason", "no state recorded"))
        integrity = st.get("integrity", "")
        out_rows.append([r["id"], r["set"], st.get("path", os.path.relpath(plan.dest(r), root)), st.get("bytes", r["bytes_on_disk"]),
                         "sha256" if st.get("sha256") else "", st.get("sha256", ""), st.get("verified", ""), st.get("fetch_time", ""),
                         status, r["priority"], integrity])
        if st.get("sha256") and st.get("status") in ("ok", "skipped_present"):
            sums.append("%s  %s\n" % (st["sha256"], st["path"]))
    header = ["id", "set", "path", "bytes", "checksum_kind", "checksum_value", "verified_against", "fetch_time", "status", "priority", "integrity"]
    with open(os.path.join(root, "MANIFEST_FETCHED.tsv"), "w", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(header)
        w.writerows(out_rows)
    with open(os.path.join(root, "SHA256SUMS"), "w") as f:
        f.writelines(sums)
    log("report rows=%d sums=%d" % (len(out_rows), len(sums)))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--manifest", required=True)
    p.add_argument("--dest", required=True)
    p.add_argument("--report", action="store_true")
    p.add_argument("--ids")
    p.add_argument("--max-priority", type=int)
    p.add_argument("--total", type=int, default=TOTAL_LIMIT)
    p.add_argument("--host-limit", type=int, default=HOST_LIMIT)
    p.add_argument("--total-cap", type=int, default=TOTAL_CAP)
    args = p.parse_args(argv)
    if args.total > TOTAL_LIMIT or args.host_limit > HOST_LIMIT:
        p.error("connection limits are at most %d in total and %d per host" % (TOTAL_LIMIT, HOST_LIMIT))
    return run_report(args) if args.report else run_fetch(args)


if __name__ == "__main__":
    sys.exit(main())
