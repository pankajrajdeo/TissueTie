import json, os, shutil, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "common"))
import numpy as np
import tifffile
import adapt

a, inp = adapt.args()
if adapt.needs_fluorescence(inp, a.out, 'PHARAOH'):
    raise SystemExit(0)
TT = "<work>"
mol, he = adapt.load(inp)
wm, wh = inp["mol_px_um"], inp["he_px_um"]
stage = a.out + "/pharaoh_in"
shutil.rmtree(stage, ignore_errors=True)
os.makedirs(stage)
tifffile.imwrite(stage + "/dapi.ome.tif", mol.astype(np.uint16), ome=True, metadata={"axes": "YX", "PhysicalSizeX": wm[0], "PhysicalSizeY": wm[1], "PhysicalSizeXUnit": "µm", "PhysicalSizeYUnit": "µm"}, tile=(512, 512), compression="zlib")
tifffile.imwrite(stage + "/he.ome.tif", he, ome=True, photometric="rgb", metadata={"axes": "YXS", "PhysicalSizeX": wh[0], "PhysicalSizeY": wh[1], "PhysicalSizeXUnit": "µm", "PhysicalSizeYUnit": "µm"}, tile=(512, 512), compression="zlib")
run = a.out + "/pharaoh_out"
shutil.rmtree(run, ignore_errors=True)
env = dict(os.environ, QT_QPA_PLATFORM="offscreen", MPLBACKEND="Agg")
cmd = [sys.executable, f"{TT}/comparators/src/PHARAOH/version_5.0_macos_linux/run_pharaoh.py", "--moving", stage + "/dapi.ome.tif", "--fixed", stage + "/he.ome.tif", "--run-dir", run, "--monitor"]
r = subprocess.run(cmd, capture_output=True, text=True, env=env)
open(a.out + "/pharaoh.log", "w").write(r.stdout[-6000:] + "\n" + r.stderr[-3000:])
shutil.rmtree(stage, ignore_errors=True)
hp = run + "/dapi_to_he_homography_level0.json"
if not os.path.exists(hp):
    if "not reliable for this image pair" in r.stdout:
        raise SystemExit("PHARAOH's automatic registration found too few ORB and SIFT matches and asked for a manual initial alignment in its GUI, which a batch run cannot give; no transform")
    rt = [l for l in (r.stdout + "\n" + r.stderr).splitlines() if l.startswith("RuntimeError:")]
    if rt:
        raise SystemExit("PHARAOH stopped: " + rt[-1][:250])
    raise SystemExit((r.stderr.strip().splitlines() or ["PHARAOH wrote no homography"])[-1])
H = np.array(json.load(open(hp))["homography_3x3"], float)
adapt.done(a.out, matrix_px=H.tolist(), notes="PHARAOH 5.0 headless run_pharaoh.py --moving dapi --fixed he --monitor; research licence, comparison only; level-0 homography read as pixel to pixel")
shutil.rmtree(run, ignore_errors=True)
