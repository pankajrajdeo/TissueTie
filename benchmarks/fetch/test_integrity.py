import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import integrity


class StateFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, ".state"))
        os.makedirs(os.path.join(self.root, "sets", "s"))
        with open(os.path.join(self.root, "sets", "s", "m.h5"), "wb") as f:
            f.write(b"\x89HDF\r\n\x1a\n" + b"0" * 100)
        with open(os.path.join(self.root, "sets", "s", "bad.h5"), "wb") as f:
            f.write(b"not hdf5 at all")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, obj):
        with open(os.path.join(self.root, ".state", name), "w") as f:
            json.dump(obj, f)

    def test_set_level_state_files_are_skipped(self):
        self.write("bins_s.json", {"status": "ok", "set": "s", "kept": []})
        self.write("matrix_s.json", {"status": "ok", "set": "s", "kept": []})
        self.write("1.json", {"id": "1", "status": "ok", "path": "sets/s/m.h5"})
        self.assertEqual(integrity.main(["--dest", self.root]), 0)
        with open(os.path.join(self.root, ".state", "1.json")) as f:
            self.assertTrue(json.load(f)["integrity"].startswith("ok"))

    def test_a_file_that_is_not_hdf5_fails(self):
        self.write("2.json", {"id": "2", "status": "ok", "path": "sets/s/bad.h5"})
        self.assertEqual(integrity.main(["--dest", self.root]), 1)


if __name__ == "__main__":
    unittest.main()
