import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "common"))
import numpy as np
import cv2
import adapt

a, inp = adapt.args()
import palom

mol, he = adapt.load(inp)
he_gray = cv2.cvtColor(he, cv2.COLOR_RGB2GRAY) if he.ndim == 3 else he
mol = cv2.cvtColor(mol, cv2.COLOR_RGB2GRAY) if mol.ndim == 3 else mol
if a.setting == "recommended":
    from palom import register_dev
    M = np.vstack([register_dev.search_then_register(he_gray, mol, n_keypoints=10000, max_size=2000, auto_mask=True, plot_match_result=False), [0, 0, 1]])
    how = "palom.register_dev.search_then_register(ref=he grey, moving=mol, n_keypoints=10000, auto_mask=True) with the arguments palom align-he ships as defaults: the orientation and intensity search behind the documented palom align-he command"
else:
    aligner = palom.align.Aligner(he_gray, mol, he_gray, mol, 1.0, 1.0)
    kw = dict(n_keypoints=4000, plot_match_result=False) if a.setting == "readme4000" else dict(plot_match_result=False)
    aligner.coarse_register_affine(**kw)
    M = np.asarray(aligner.affine_matrix, float)
    how = f"Aligner.coarse_register_affine({kw}), the README multimodal example uses n_keypoints=4000"
adapt.done(a.out, matrix_px=M.tolist(), notes=f"palom {how}; ref=he grey, moving=mol; the block-wise phase-correlation stage is not scored")
