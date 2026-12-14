from dataclasses import dataclass, field

import numpy as np

from ..transforms import base_matrix, record_of

BRIGHTFIELD, FLUORESCENCE = "brightfield", "fluorescence"
KINDS = (BRIGHTFIELD, FLUORESCENCE)


@dataclass
class Candidate:
    name: str
    proposer: str
    method: str
    fitted_on: str
    transform: dict
    evidence: dict = field(default_factory=dict)
    family: str = "proposed"

    @property
    def matrix(self) -> np.ndarray | None:
        return None if self.transform.get("warp") else base_matrix(self.transform)

    def describe(self) -> dict:
        warp = self.transform.get("warp")
        brief = record_of(self.transform)
        if warp:
            brief = {**brief, "warp": {k: v for k, v in warp.items() if k not in ("controls", "shifts", "support")}}
        return {"name": self.name, "proposer": self.proposer, "method": self.method, "fitted_on": self.fitted_on,
                "family": self.family, "evidence": self.evidence, "transform": brief}


@dataclass
class Reference:
    """An image in the layer's own frame: pixel (0, 0) sits at ORIGIN_UM (layer µm) and each pixel is UM_PER_PX."""

    image: np.ndarray
    um_per_px: float
    kind: str = BRIGHTFIELD
    origin_um: tuple = (0.0, 0.0)
    source: str = ""
    size_estimated: bool = False

    @property
    def extent_um(self) -> tuple[float, float]:
        return self.image.shape[1] * self.um_per_px, self.image.shape[0] * self.um_per_px

    def describe(self) -> dict:
        return {"source": self.source, "kind": self.kind, "um_per_px": round(self.um_per_px, 6),
                "shape": [int(self.image.shape[0]), int(self.image.shape[1])], "origin_um": list(self.origin_um),
                "size_estimated": self.size_estimated}


def guess_kind(image: np.ndarray) -> str:
    grey = image if image.ndim == 2 else image[..., :3].mean(axis=-1)
    return FLUORESCENCE if float(np.median(grey)) < 90.0 else BRIGHTFIELD
