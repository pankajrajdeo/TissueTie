import tifffile, sys, tarfile, io
d="<benchmark_archive>/sets/hd_Human_Colon_Cancer"
with tifffile.TiffFile(d+"/Visium_HD_Human_Colon_Cancer_tissue_image.btf") as t:
    print(len(t.series), [ (s.shape, s.axes, len(s.levels)) for s in t.series][:3])
    p=t.pages[0]
    print(p.shape, p.dtype, {k:(v.value if hasattr(v,'value') else v) for k,v in list(p.tags.items())[:0]})
    for name in ("XResolution","YResolution","ResolutionUnit","ImageDescription","Software"):
        tg=p.tags.get(name); print(name, (str(tg.value)[:300] if tg else None))
tf=tarfile.open(d+"/Visium_HD_Human_Colon_Cancer_spatial.tar.gz")
m=tf.extractfile("spatial/cytassist_image.tiff").read()
with tifffile.TiffFile(io.BytesIO(m)) as t:
    p=t.pages[0]; print("cytassist", p.shape, p.dtype)
    for name in ("XResolution","ResolutionUnit","ImageDescription"):
        tg=p.tags.get(name); print(name, (str(tg.value)[:300] if tg else None))
