import numpy as np

LONG_NAME = "Xenium_Prime_Cervical_Cancer_FFPE_he_imagealignment_with_a_very_long_name_that_has_no_break_in_it.csv"


def section_windows(columns: int = 88, rows: int = 70, seed: int = 3) -> list[dict]:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:rows, 0:columns]
    angle = np.arctan2(yy - rows / 2, xx - columns / 2)
    wobble = 1 + 0.12 * np.sin(3 * angle + 1) + 0.07 * np.sin(7 * angle)
    inside = (((xx - columns / 2) / (columns / 2 * 0.95 * wobble)) ** 2 + ((yy - rows / 2) / (rows / 2 * 0.95 * wobble)) ** 2) <= 1
    inside &= ~(((xx - 20) ** 2 + (yy - 40) ** 2) < 30)
    windows = []
    for y, x in zip(*np.nonzero(inside)):
        u, v = (x + y - 1) // 2, (x - y - 1) // 2
        role = "fit" if (x + y) % 2 == 0 else ("select" if (u + v // 2) % 2 else "report")
        k = rng.random()
        if k < 0.006:
            state, length = "not_measurable", None
        elif k < 0.012 + 0.02 * (x > columns * 0.8):
            state, length = "inconclusive", None
        else:
            state, length = "measured", float(abs(rng.normal(0.9, 0.7)) + (40 if k > 0.995 else 0))
        offset = None if length is None else [round(length * 0.6, 3), round(-length * 0.8, 3)]
        windows.append({"x": int(x), "y": int(y), "size_um": 160.0, "state": state, "n_points": int(rng.integers(30, 400)), "offset_um": offset,
                        "length_um": length, "set": role, "report": role == "report",
                        "reason": "Ambiguous: a second separated peak is nearly as high." if state == "inconclusive" else None})
    return windows


def synthetic_view(windows: list[dict] | None = None, overlay=None) -> dict:
    windows = windows or section_windows()
    block = {"route": "nucleus centroids", "n_measured": sum(w["state"] == "measured" for w in windows), "covered_share": 0.99,
             "largest_unread_share": 0.01, "needs": {"covered_share": 0.75, "largest_unread_share_max": 0.15},
             "limits_um": {"nucleus_level": 3.0, "tissue_level": 28.0}, "window_map": windows}
    return {"section": "cervix", "layer": "layer", "tier": "nucleus_verified", "residual_um": 1.63, "limits": {"nucleus_um": 3, "tissue_um": 28},
            "basis": "nucleus centroids", "verdict": f"cervix/layer: nucleus_verified, 1.63 um on tissue the transform was not fitted to; transform: Explorer alignment {LONG_NAME}",
            "details": [], "measurement": block, "source": f"Explorer alignment <benchmark_archive>/sets/cervix_5k/{LONG_NAME}",
            "next": [], "inputs": [{"path": f"/a/b/{LONG_NAME}", "size": 123, "sha256": "ab" * 32}], "settings": [], "version": "tissuetie 0.2.0.dev0",
            "overlay": overlay}
