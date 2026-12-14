from dataclasses import dataclass

REGION_LIMIT_UM = 100


@dataclass(frozen=True)
class Settings:
    nucleus_residual_um: float = 3
    tissue_residual_um: float = 28
    covered_share_min: float = 0.5
    window_covered_share_min: float = 0.75
    unread_share_max: float = 0.15
    passed_share_min: float = 0.9
