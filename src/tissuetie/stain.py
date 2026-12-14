from dataclasses import dataclass

import numpy as np

RGB_FROM_HED = np.array([[0.65, 0.70, 0.29], [0.07, 0.99, 0.11], [0.27, 0.57, 0.78]])
RGB_FROM_HED = RGB_FROM_HED / np.linalg.norm(RGB_FROM_HED, axis=1, keepdims=True)
HED_FROM_RGB = np.linalg.inv(RGB_FROM_HED).astype(np.float32)


@dataclass(frozen=True)
class FeatureSettings:
    h_threshold: float = 0.3
    smooth_um: float = 0.5
    open_um: float = 0.75
    min_nucleus_um2: float = 12.0
    nucleus_um2: float = 35.0
    blob_um: float = 1.5
    background_um: float = 10.0
    contrast_z: float = 2.0
    scales_um: tuple = (1.5, 2.5, 3.5)
    noise_cap: float = 1.5
    separation_um: float = 2.5
    glass_level: int = 215
    glass_margin_um: float = 1.0
    green_weight: float = 0.25


def hed(rgb: np.ndarray) -> np.ndarray:
    od = -np.log10(np.maximum(rgb.astype(np.float32), 1.0) / 255.0)
    return od @ HED_FROM_RGB
