import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v3_common as C

C.V23 = "<work>/validation/V6/V3"
C.runset = lambda sid: "v6x"
step = sys.argv.pop(1)
if step == "placements":
    import v3_placements as M
elif step == "assignment":
    import v3_assignment as M
else:
    raise SystemExit("step must be placements or assignment")
M.main()
