import sys
import h5py
import numpy as np

src, out = sys.argv[1:3]
with h5py.File(src, "r") as f:
    m = f["matrix"]
    barcodes = m["barcodes"][:].astype(str)
    indptr = m["indptr"][:]
    csum = np.concatenate([[0], np.cumsum(m["data"][:], dtype=np.float64)])
total = csum[indptr[1:]] - csum[indptr[:-1]]
np.savez(out, barcodes=barcodes, total=total)
print(src, len(barcodes), float(total.sum()))
