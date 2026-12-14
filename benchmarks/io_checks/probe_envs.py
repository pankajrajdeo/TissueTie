import importlib
import sys

names = ["numpy", "scipy", "pandas", "pyarrow", "tifffile", "zarr", "imagecodecs", "cv2", "PIL", "pydantic", "yaml", "skimage", "matplotlib"]
out = {}
for n in names:
    try:
        m = importlib.import_module(n)
        out[n] = getattr(m, "__version__", "ok")
    except Exception as exc:
        out[n] = f"MISSING {type(exc).__name__}"
print(sys.executable, sys.version.split()[0])
print(out)
