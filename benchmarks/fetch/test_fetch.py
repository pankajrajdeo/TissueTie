import csv
import hashlib
import http.server
import io
import json
import os
import re
import struct
import sys
import tempfile
import threading
import unittest
import zipfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch


def make_zip(members, compression):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buf.getvalue()


def corrupt_central_crc(blob, name):
    i = blob.find(b"PK\x01\x02")
    while i >= 0:
        nlen = struct.unpack_from("<H", blob, i + 28)[0]
        if blob[i + 46:i + 46 + nlen] == name.encode():
            out = bytearray(blob)
            crc = struct.unpack_from("<I", out, i + 16)[0]
            struct.pack_into("<I", out, i + 16, crc ^ 0xFFFFFFFF)
            return bytes(out)
        i = blob.find(b"PK\x01\x02", i + 4)
    raise AssertionError("member not found")


class Handler(http.server.BaseHTTPRequestHandler):
    files = {}
    honour_ranges = True
    log = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        data = self.files.get(self.path)
        if data is None:
            self.send_error(404)
            return
        rng = self.headers.get("Range")
        Handler.log.append((self.path, rng))
        if rng and self.honour_ranges:
            m = re.match(r"bytes=(\d*)-(\d*)$", rng)
            a, b = m.group(1), m.group(2)
            if a == "":
                start, end = max(0, len(data) - int(b)), len(data) - 1
            else:
                start = int(a)
                end = min(int(b), len(data) - 1) if b else len(data) - 1
            body = data[start:end + 1]
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, len(data)))
        else:
            body = data
            self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class ServerCase(unittest.TestCase):
    def setUp(self):
        self.saved = (fetch.FREE_FLOOR, fetch.BACKOFF)
        fetch.FREE_FLOOR = 0
        Handler.files = {}
        Handler.honour_ranges = True
        Handler.log = []
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        fetch.FREE_FLOOR, fetch.BACKOFF = self.saved
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def partial(self):
        return os.path.join(self.tmp.name, "out.partial")


class ZipRangeReader(ServerCase):
    payload = bytes(range(256)) * 4000
    other = os.urandom(2_000_000)

    def serve_zip(self, compression):
        blob = make_zip({"a/other.bin": self.other, "a/wanted.bin": self.payload}, compression)
        Handler.files["/z.zip"] = blob
        return blob

    def test_deflated_member_is_read_by_range_and_matches(self):
        blob = self.serve_zip(zipfile.ZIP_DEFLATED)
        budget = fetch.Budget(len(blob))
        hashes, info = fetch.fetch_member(self.base + "/z.zip", "a/wanted.bin", self.partial(), len(self.payload), budget)
        with open(self.partial(), "rb") as f:
            self.assertEqual(f.read(), self.payload)
        self.assertEqual(hashes.crc, zlib.crc32(self.payload))
        self.assertEqual(hashes.sha.hexdigest(), hashlib.sha256(self.payload).hexdigest())
        self.assertTrue(all(r is not None for _, r in Handler.log))
        self.assertLess(budget.used, len(blob))

    def test_stored_member(self):
        self.serve_zip(zipfile.ZIP_STORED)
        hashes, info = fetch.fetch_member(self.base + "/z.zip", "a/wanted.bin", self.partial(), len(self.payload), fetch.Budget(10**9))
        self.assertEqual(info["method"], 0)
        with open(self.partial(), "rb") as f:
            self.assertEqual(f.read(), self.payload)

    def test_planted_wrong_crc_fails(self):
        blob = self.serve_zip(zipfile.ZIP_DEFLATED)
        Handler.files["/z.zip"] = corrupt_central_crc(blob, "a/wanted.bin")
        with self.assertRaises(fetch.Mismatch):
            fetch.fetch_member(self.base + "/z.zip", "a/wanted.bin", self.partial(), len(self.payload), fetch.Budget(10**9))

    def test_server_ignoring_ranges_is_an_error_not_a_download(self):
        self.serve_zip(zipfile.ZIP_DEFLATED)
        Handler.honour_ranges = False
        with self.assertRaises(fetch.RangeNotHonoured):
            fetch.fetch_member(self.base + "/z.zip", "a/wanted.bin", self.partial(), len(self.payload), fetch.Budget(10**9))
        self.assertFalse(os.path.exists(self.partial()))

    def test_budget_cap_stops_the_read(self):
        self.serve_zip(zipfile.ZIP_STORED)
        with self.assertRaises(fetch.BudgetExceeded):
            fetch.fetch_member(self.base + "/z.zip", "a/wanted.bin", self.partial(), len(self.payload), fetch.Budget(5000))

    def test_missing_member_is_permanent(self):
        self.serve_zip(zipfile.ZIP_DEFLATED)
        with self.assertRaises(fetch.Permanent):
            fetch.fetch_member(self.base + "/z.zip", "a/none.bin", self.partial(), 10, fetch.Budget(10**9))


def write_manifest(path, rows):
    cols = ["id", "set", "source_url", "member_path", "bytes_on_disk", "bytes_transferred", "checksum", "licence", "used_for", "truth", "priority", "running_total_gb"]
    with open(path, "w", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(cols)
        for r in rows:
            w.writerow([r.get(c, "") for c in cols])


class EndToEnd(ServerCase):
    def setUp(self):
        super().setUp()
        self.whole = os.urandom(3_000_000)
        self.member = b"morphology " * 50000
        Handler.files["/whole.bin"] = self.whole
        Handler.files["/z.zip"] = make_zip({"d/m.tif": self.member}, zipfile.ZIP_DEFLATED)
        self.manifest = os.path.join(self.tmp.name, "manifest.tsv")
        self.dest = os.path.join(self.tmp.name, "dest")
        os.makedirs(self.dest)
        crc = "%08x" % zlib.crc32(self.member)
        self.rows = [
            {"id": "1", "set": "s", "source_url": self.base + "/whole.bin", "bytes_on_disk": str(len(self.whole)), "bytes_transferred": str(len(self.whole)),
             "checksum": "md5:" + hashlib.md5(self.whole).hexdigest(), "priority": "1"},
            {"id": "2", "set": "s", "source_url": self.base + "/z.zip", "member_path": "d/m.tif", "bytes_on_disk": str(len(self.member)),
             "bytes_transferred": str(len(Handler.files["/z.zip"])), "checksum": "crc32:%s (zip central directory)" % crc, "priority": "2"},
        ]
        write_manifest(self.manifest, self.rows)

    def run_main(self, *extra):
        return fetch.main(["--manifest", self.manifest, "--dest", self.dest] + list(extra))

    def test_fetch_skip_and_report(self):
        self.assertEqual(self.run_main(), 0)
        with open(os.path.join(self.dest, "sets", "s", "whole.bin"), "rb") as f:
            self.assertEqual(f.read(), self.whole)
        before = len(Handler.log)
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(len(Handler.log), before)
        with open(os.path.join(self.dest, ".state", "1.json")) as f:
            self.assertEqual(json.load(f)["status"], "skipped_present")
        self.assertEqual(self.run_main("--report"), 0)
        with open(os.path.join(self.dest, "SHA256SUMS")) as f:
            self.assertEqual(len(f.read().splitlines()), 2)

    def test_wrong_md5_fails_after_the_attempt_limit(self):
        self.rows[0]["checksum"] = "md5:" + "0" * 32
        write_manifest(self.manifest, self.rows)
        fetch.BACKOFF = (0,)
        self.assertEqual(self.run_main("--ids", "1"), 1)
        with open(os.path.join(self.dest, ".state", "1.json")) as f:
            st = json.load(f)
        self.assertEqual(st["status"], "failed")
        self.assertEqual(st["attempts"], fetch.ATTEMPTS)
        self.assertFalse(os.path.exists(os.path.join(self.dest, "sets", "s", "whole.bin")))

    def test_free_space_floor_stops_the_plan(self):
        fetch.FREE_FLOOR = 10**18
        self.assertEqual(self.run_main(), 1)
        with open(os.path.join(self.dest, ".state", "1.json")) as f:
            self.assertEqual(json.load(f)["status"], "not_attempted")
        self.assertEqual(Handler.log, [])

    def test_resume_continues_a_partial_file(self):
        dest = os.path.join(self.dest, "sets", "s")
        os.makedirs(dest)
        with open(os.path.join(dest, "whole.bin.partial"), "wb") as f:
            f.write(self.whole[:1_000_000])
        self.assertEqual(self.run_main("--ids", "1"), 0)
        self.assertEqual(Handler.log[0][1], "bytes=1000000-")
        with open(os.path.join(dest, "whole.bin"), "rb") as f:
            self.assertEqual(f.read(), self.whole)

    def test_ranged_request_answered_with_200_is_retried_then_fails_without_a_download(self):
        Handler.honour_ranges = False
        fetch.BACKOFF = (0,)
        self.assertEqual(self.run_main("--ids", "2"), 1)
        with open(os.path.join(self.dest, ".state", "2.json")) as f:
            st = json.load(f)
        self.assertEqual(st["status"], "failed")
        self.assertEqual(st["attempts"], fetch.ATTEMPTS)
        self.assertEqual(len(Handler.log), fetch.ATTEMPTS)
        self.assertFalse(os.path.exists(os.path.join(self.dest, "sets", "s", "m.tif")))

    def test_total_cap_stops_the_plan(self):
        self.assertEqual(self.run_main("--total-cap", "1000"), 1)
        self.assertEqual(Handler.log, [])


if __name__ == "__main__":
    unittest.main()
