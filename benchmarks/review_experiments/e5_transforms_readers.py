"""Q5: conventions and readers. Output: results/review_experiments/e5_transforms_readers.json"""
import json
import tempfile
from pathlib import Path

from common import *
import pandas as pd
import tifffile

from tissuetie import export
from tissuetie.propose import readers, nucleus_density
from tissuetie.propose.footprint import coarse_candidates
from tissuetie.tissue import TissueMask, TissueSettings
from tissuetie.transforms import apply_transform

out = {}

# 1. Visium HD: the lattice pitch is hard-coded to 100 um
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    rows = []
    um_px = 0.35
    for r in range(40):
        for c in range(60):
            rows.append((f"b{r}_{c}", 1, r, c, 1000 + r * 2.0 / um_px, 1000 + c * 2.0 / um_px))
    pd.DataFrame(rows, columns=readers.POSITION_COLUMNS).to_parquet(d / "tissue_positions.parquet")
    pos = readers.read_positions(d / "tissue_positions.parquet")
    est = readers.lattice_um_per_px(pos)
    out["visium_hd_2um_bins"] = {"true_um_per_fullres_px": um_px, "estimated_by_lattice_um_per_px": est, "ratio": est / um_px}
    from tissuetie import inputs
    mol = inputs.read_molecular(d / "tissue_positions.parquet")
    span_true = (pos["pxl_col_in_fullres"].max() - pos["pxl_col_in_fullres"].min()) * um_px
    span_read = np.ptp(mol.xy[:, 0])
    out["visium_hd_2um_bins"]["read_molecular_x_span_um"] = float(span_read)
    out["visium_hd_2um_bins"]["true_x_span_um"] = float(span_true)
    out["visium_hd_2um_bins"]["note"] = "synthetic 2 um square bin grid, array_col +1 per bin"

# 2. Explorer matrix direction: export writes fixed px -> H&E px; third-party readers treat the file as H&E px -> fixed px
th = np.deg2rad(2.0)
M = np.eye(3)
M[:2, :2] = [[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]]
M[:2, 2] = [1500.0, -900.0]
fixed_um, he_um = 0.2125, 0.25
P = export.explorer_matrix({"matrix": M.tolist()}, he_um, fixed_um)
pts_um = np.array([[1000.0, 1000.0], [5000.0, 2000.0], [8000.0, 7000.0]])
truth_he_um = apply_transform({"matrix": M.tolist()}, pts_um)
# convention read in spatialdata-io (xenium_aligned_image: Affine(alignment) on the H&E image into the global/DAPI pixel frame) and HEST (align_xenium_df: file maps H&E to DAPI)
dapi_px = pts_um / fixed_um
he_px_if_file_is_he_to_dapi = (np.linalg.inv(P) @ np.c_[dapi_px, np.ones(3)].T).T[:, :2]
he_px_if_file_is_dapi_to_he = (P @ np.c_[dapi_px, np.ones(3)].T).T[:, :2]
out["explorer_matrix_direction"] = {
    "pts_dapi_um": pts_um.tolist(), "truth_he_px": (truth_he_um / he_um).tolist(),
    "he_px_if_file_maps_dapi_to_he": he_px_if_file_is_dapi_to_he.tolist(),
    "he_px_if_file_maps_he_to_dapi_(spatialdata-io, hest)": he_px_if_file_is_he_to_dapi.tolist(),
    "error_um_if_third_party_convention": np.hypot(*((he_px_if_file_is_he_to_dapi - truth_he_um / he_um) * he_um).T).tolist()}

# 3. detect_nuclei centroid: half-pixel
um = 0.5
img = np.full((100, 100, 3), 235, np.uint8)
yy, xx = np.mgrid[0:100, 0:100]
ci, cj = 50, 40  # pixel index of the blob centre (row, col)
blob = (xx - cj) ** 2 + (yy - ci) ** 2 <= 6 ** 2
img[blob] = (90, 50, 140)
det = nucleus_density.detect_nuclei(img, um)
true_um_edge_convention = np.array([(cj + 0.5) * um, (ci + 0.5) * um])
got = det * um
out["detect_nuclei_half_pixel"] = {"n_detected": int(len(det)), "returned_um (as _he_nuclei computes: index * um)": got.tolist(),
                                   "true_centre_um (pixel centre, edge convention)": true_um_edge_convention.tolist(),
                                   "bias_um": (got[0] - true_um_edge_convention).tolist() if len(det) else None}

# 4. 16-bit and RGBA, non-square pixels, TIFF with a Y pixel size
from tissuetie.pyramid import PlainImage, _rgb
a16 = (np.random.default_rng(0).random((64, 64, 3)) * 60000).astype(np.uint16)
r = _rgb(a16)
out["sixteen_bit_rgb"] = {"input_max": int(a16.max()), "input_median": float(np.median(a16)), "after_rgb_median": float(np.median(r)),
                         "share_saturated_255": float((r == 255).mean())}
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "ns.ome.tiff"
    tifffile.imwrite(p, np.zeros((300, 400, 3), np.uint8), photometric="rgb", ome=True,
                     metadata={"axes": "YXS", "PhysicalSizeX": 0.25, "PhysicalSizeXUnit": "µm", "PhysicalSizeY": 0.5, "PhysicalSizeYUnit": "µm"})
    from tissuetie.pyramid import Pyramid
    with Pyramid(p) as pyr:
        out["non_square_pixels"] = {"declared_x_um": 0.25, "declared_y_um": 0.5, "pyramid_um_per_px_used_for_both": pyr.um_per_px,
                                    "height_um_reported": pyr.height * pyr.um_per_px, "true_height_um": 300 * 0.5}

# 5. coarse orientation on a symmetric footprint: is the true orientation among the COARSE_KEEP kept?
from tissuetie.align import COARSE_KEEP
um_m = 8.0
mask = np.zeros((400, 400), bool)
Y, X = np.mgrid[0:400, 0:400]
mask |= ((X - 200) / 150) ** 2 + ((Y - 200) / 150) ** 2 <= 1
mask |= (X > 290) & (X < 300) & (Y > 190) & (Y < 215)
ts = TissueSettings(um_per_px=um_m, porous=True, close_um=40.0)
tissue = TissueMask(mask, um_m, 20.0, ts)
rng = np.random.default_rng(0)
cloud = rng.uniform(-1, 1, (6000, 2)) * 1200
cloud = cloud[np.hypot(*cloud.T) <= 1200]
cloud = np.vstack([cloud, np.c_[rng.uniform(1170, 1250, 60), rng.uniform(-60, 60, 60)]])
res = {}
for name, d in (("identity", np.eye(2)), ("rot90", np.array([[0, -1], [1, 0]])), ("rot180", -np.eye(2)), ("flip_x", np.diag([-1., 1.]))):
    true_lin = d
    layer = cloud @ np.linalg.inv(true_lin).T
    cands = coarse_candidates(layer + 5000.0, tissue, {"matrix": np.eye(3).tolist()})
    ranked = [c["name"].split("@")[0] for c in cands]
    res[name] = {"rank_of_true_orientation": ranked.index(name) + 1, "kept_by_search": ranked[:COARSE_KEEP],
                 "top_ious": [c["coarse_iou"] for c in cands[:4]]}
out["coarse_orientation_nearly_circular_tissue"] = res
json.dump(out, open(RESULTS / "e5_transforms_readers.json", "w"), indent=1, default=str)
print(json.dumps(out, indent=1, default=str))
