import glob, re, sys, zipfile
import tifffile

A = "<benchmark_archive>/sets"
for s in ("crc_P1", "crc_P2", "crc_P5"):
    for f in sorted(glob.glob(A + "/" + s + "/*.ome.tif")):
        with tifffile.TiffFile(f) as t:
            p = t.series[0]
            ome = t.ome_metadata or ""
            print(s, f.split("/")[-1][-34:], p.axes, p.shape, p.dtype, "levels", [l.shape for l in p.levels], re.findall(r'PhysicalSize[XY]="[0-9.e-]+"', ome)[:2])
z = zipfile.ZipFile(A + "/zenodo_21713660/UnumLocalia.zip")
for i in z.infolist()[:80]:
    print(i.filename, i.file_size)
