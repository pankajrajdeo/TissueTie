import hashlib
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch
import fetch_hd_matrix
import fetch_tar
from test_fetch import Handler
from test_fetch_tar import FILES, TarStream, make_targz


class MatrixStream(TarStream):
    def setUp(self):
        super().setUp()
        self.saved_cfg = fetch_hd_matrix.configure()
        FILES["binned_outputs/square_002um/filtered_feature_bc_matrix.h5"] = os.urandom(30000)
        self.blob = make_targz(FILES)
        Handler.files["/b.tar.gz"] = self.blob

    def tearDown(self):
        del FILES["binned_outputs/square_002um/filtered_feature_bc_matrix.h5"]
        fetch_hd_matrix.restore(self.saved_cfg)
        super().tearDown()

    def test_keeps_only_the_two_filtered_matrices(self):
        self.assertEqual(fetch_tar.run_set(self.root, "s", self.url, len(self.blob)), 0)
        with open(os.path.join(self.root, ".state", "matrix_s.json")) as f:
            st = json.load(f)
        kept = {k["path"]: k for k in st["kept"]}
        self.assertEqual(sorted(kept), ["binned_outputs/square_002um/filtered_feature_bc_matrix.h5", "binned_outputs/square_008um/filtered_feature_bc_matrix.h5"])
        for name, k in kept.items():
            self.assertEqual(k["sha256"], hashlib.sha256(FILES[name]).hexdigest())
        self.assertFalse(os.path.exists(os.path.join(self.root, ".state", "bins_s.json")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "sets", "s", "binned_outputs", "square_008um", "spatial")))

    def test_collect_numbers_after_the_existing_rows_and_leaves_the_bins_table(self):
        fetch_tar.run_set(self.root, "s", self.url, len(self.blob))
        arch = os.path.join(self.tmp.name, "a.tsv")
        with open(arch, "w") as f:
            f.write("set\tsource_url\tbytes\ns\t%s\t%d\n" % (self.url, len(self.blob)))
        out = os.path.join(self.tmp.name, "m.tsv")
        self.assertEqual(fetch_hd_matrix.main(["--archives", arch, "--dest", self.root, "--collect", "--manifest-out", out]), 0)
        rows = [r.split("\t") for r in open(out).read().splitlines()[1:]]
        self.assertEqual([r[0] for r in rows], ["293", "294"])
        self.assertFalse(os.path.exists(os.path.join(self.root, "binned_archives.tsv")))


for _name in [n for n in dir(TarStream) if n.startswith("test_") and n not in vars(MatrixStream)]:
    setattr(MatrixStream, _name, None)


if __name__ == "__main__":
    unittest.main()
