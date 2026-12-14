import json, cv2, numpy as np, tifffile, sys
sid = sys.argv[1]
d = f"<work>/comparators/work/hd/{sid}"
inp = json.load(open(d + "/inputs.json"))
he = tifffile.imread(d + "/he.tif"); cyt = tifffile.imread(d + "/mol.tif")
pts = np.load(d + "/points.npz")
he_um, cyt_um = inp["he_px_um"][0], inp["mol_px_um"][0]
a = cv2.cvtColor(he, cv2.COLOR_RGB2BGR).copy()
c = cv2.cvtColor(cyt, cv2.COLOR_RGB2BGR).copy()
sel = np.arange(0, len(pts["layer_um"]), 40)
for lp, ip in zip(pts["layer_um"][sel], pts["image_um"][sel]):
    cv2.circle(c, (int(lp[0] / cyt_um), int(lp[1] / cyt_um)), 2, (0, 0, 255), -1)
    cv2.circle(a, (int(ip[0] / he_um), int(ip[1] / he_um)), 3, (0, 0, 255), -1)
s = 900 / max(a.shape)
cv2.imwrite(d + "/ov_he.jpg", cv2.resize(a, None, fx=s, fy=s))
s = 900 / max(c.shape)
cv2.imwrite(d + "/ov_cyt.jpg", cv2.resize(c, None, fx=s, fy=s))
