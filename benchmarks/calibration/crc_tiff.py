"""Structure of the reference TIFF of the development pair crc_P1: series, axes, shapes and channel names."""
import argparse
import re
from pathlib import Path

D = Path("<benchmark_archive>/sets/crc_P1")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.parse_args()
    import tifffile

    with tifffile.TiffFile(D / "morphology_focus_0000.ome.tif") as tif:
        print("series", len(tif.series), flush=True)
        for s in tif.series:
            print("axes", s.axes, "shape", s.shape, "dtype", s.dtype, "levels", [(lv.axes, lv.shape) for lv in s.levels], flush=True)
        print("pages", len(tif.pages), [(p.shape, p.dtype, p.photometric) for p in tif.pages[:4]], flush=True)
        xml = tif.ome_metadata or ""
        print(re.sub(r"\s+", " ", xml)[:2500], flush=True)
        for lv in tif.series[0].levels[-1:]:
            a = lv.asarray()
            print("last level", a.shape, a.dtype, [(float(a[c].min()), float(a[c].max()), float(a[c].mean())) for c in range(a.shape[0])] if a.ndim == 3 and lv.axes[0] == "C" else (float(a.min()), float(a.max())), flush=True)


if __name__ == "__main__":
    main()
