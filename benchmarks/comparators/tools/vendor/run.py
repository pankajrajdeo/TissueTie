import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "common"))
import adapt

a, inp = adapt.args()
v = inp.get("vendor")
if inp["set"] in ("xenium_10x_landmarks", "xenium_vendor_matrix", "visium_hd_bins"):
    adapt.not_applicable(a.out, "the 10x alignment file is the reference itself, so it cannot be scored against it")
elif not v:
    adapt.not_applicable(a.out, "no vendor alignment ships with this layer (no Space Ranger frame, Loupe or Explorer file)")
elif v.get("kind") == "error":
    raise SystemExit(v["error"])
elif "planted" in inp["mol"]:
    adapt.not_applicable(a.out, "the vendor file describes the layer as shipped, not a pre-oriented or planted copy")
else:
    adapt.done(a.out, matrix_um=v["matrix_um"], manual_steps=0, notes=f"vendor placement read from {v.get('file', 'the Space Ranger frame')} ({v['kind']}), no image used")
