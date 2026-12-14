import hashlib
import io
import json
import os
import sys
import tarfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch
import fetch_tar
from test_fetch import Handler, ServerCase


def make_targz(files):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as t:
        for name, data in files.items():
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            t.addfile(ti, io.BytesIO(data))
    import gzip
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode="wb") as g:
        g.write(raw.getvalue())
    return out.getvalue()


FILES = {
    "binned_outputs/square_008um/spatial/tissue_positions.parquet": b"PAR1" + os.urandom(5000),
    "binned_outputs/square_008um/spatial/scalefactors_json.json": b'{"spot_diameter_fullres": 7.3}',
    "binned_outputs/square_008um/filtered_feature_bc_matrix.h5": os.urandom(200000),
    "binned_outputs/square_002um/raw_feature_bc_matrix.h5": os.urandom(100000),
}


class TarStream(ServerCase):
    def setUp(self):
        super().setUp()
        fetch.BACKOFF = (0,)
        self.blob = make_targz(FILES)
        Handler.files["/b.tar.gz"] = self.blob
        self.root = os.path.join(self.tmp.name, "root")
        os.makedirs(os.path.join(self.root, ".state"))
        self.url = self.base + "/b.tar.gz"
        self.saved_floor = fetch_tar.FREE_FLOOR
        fetch_tar.FREE_FLOOR = 0

    def tearDown(self):
        fetch_tar.FREE_FLOOR = self.saved_floor
        super().tearDown()

    def state(self):
        with open(os.path.join(self.root, ".state", "bins_s.json")) as f:
            return json.load(f)

    def test_keeps_only_spatial_files_and_records_the_whole_archive(self):
        self.assertEqual(fetch_tar.run_set(self.root, "s", self.url, len(self.blob)), 0)
        st = self.state()
        kept = {k["path"]: k for k in st["kept"]}
        self.assertEqual(sorted(kept), sorted(n for n in FILES if "/spatial/" in n))
        for name, k in kept.items():
            self.assertEqual(k["sha256"], hashlib.sha256(FILES[name]).hexdigest())
            with open(os.path.join(self.root, "sets", "s", name), "rb") as f:
                self.assertEqual(f.read(), FILES[name])
        self.assertEqual(st["archive_sha256"], hashlib.sha256(self.blob).hexdigest())
        self.assertEqual(st["archive_bytes"], len(self.blob))
        self.assertEqual(st["members_total"], 4)
        self.assertFalse(os.path.exists(os.path.join(self.root, "sets", "s", "binned_outputs", "square_008um", "filtered_feature_bc_matrix.h5")))
        with open(os.path.join(self.root, "sets", "s", "MEMBERS_binned_outputs.txt")) as f:
            self.assertEqual(len(f.read().splitlines()), 4)
        self.assertTrue(all(r is not None for _, r in Handler.log))

    def test_corrupt_gzip_trailer_fails_the_set(self):
        bad = bytearray(self.blob)
        bad[-8] ^= 0xFF
        Handler.files["/b.tar.gz"] = bytes(bad)
        self.assertEqual(fetch_tar.run_set(self.root, "s", self.url, len(bad)), 1)
        st = self.state()
        self.assertEqual(st["status"], "failed")
        self.assertEqual(st["attempts"], fetch.ATTEMPTS)
        self.assertFalse(os.path.exists(os.path.join(self.root, "sets", "s", "binned_outputs")))

    def test_length_disagreement_is_refused(self):
        self.assertEqual(fetch_tar.run_set(self.root, "s", self.url, len(self.blob) + 1), 1)
        self.assertEqual(self.state()["status"], "failed")

    def test_ranged_request_answered_with_200_is_not_streamed(self):
        Handler.honour_ranges = False
        self.assertEqual(fetch_tar.run_set(self.root, "s", self.url, len(self.blob)), 1)
        self.assertEqual(self.state()["status"], "failed")

    def test_kept_cap_stops_the_set(self):
        saved = fetch_tar.KEPT_CAP
        fetch_tar.KEPT_CAP = 100
        try:
            self.assertEqual(fetch_tar.run_set(self.root, "s", self.url, len(self.blob)), 1)
        finally:
            fetch_tar.KEPT_CAP = saved
        self.assertIn("exceed", self.state()["reason"])

    def test_free_space_floor_stops_before_streaming(self):
        fetch_tar.FREE_FLOOR = 10**18
        self.assertEqual(fetch_tar.run_set(self.root, "s", self.url, len(self.blob)), 2)
        self.assertEqual(Handler.log, [])

    def test_collect_writes_rows_and_state(self):
        fetch_tar.run_set(self.root, "s", self.url, len(self.blob))
        arch = os.path.join(self.tmp.name, "a.tsv")
        with open(arch, "w") as f:
            f.write("set\tsource_url\tbytes\ns\t%s\t%d\n" % (self.url, len(self.blob)))
        out = os.path.join(self.tmp.name, "m.tsv")
        self.assertEqual(fetch_tar.main(["--archives", arch, "--dest", self.root, "--collect", "--manifest-out", out]), 0)
        with open(out) as f:
            lines = f.read().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[1].startswith("197\t"))
        self.assertTrue(os.path.exists(os.path.join(self.root, ".state", "197.json")))


if __name__ == "__main__":
    unittest.main()
