import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
VALIDATION = ROOT / "results" / "validation"
EXCLUDED = ["valis", "wsireg", "elastix"]
BANDS = ["within 3 um", "3 to 5 um", "5 to 28 um", "beyond 28 um"]
TIERS = ["nucleus_verified", "tissue_verified", "pending"]


def band(d):
    return BANDS[0] if d <= 3 else BANDS[1] if d <= 5 else BANDS[2] if d <= 28 else BANDS[3]


def table(rows, scope):
    out = []
    for b in BANDS:
        part = rows[rows.band == b]
        out.append({"scope": scope, "displacement_from_vendor": b, "placements": len(part),
                    **{t: int((part.tier == t).sum()) for t in TIERS}})
    return out


def main():
    c = pd.read_csv(VALIDATION / "V7_cross_check.tsv", sep="\t")
    u = c[(c.cohort_group == "Untouched") & (c.row_type == "counted") & c.displacement_class.notna() & c.tier.notna()].copy()
    u["band"] = u.displacement_um.map(band)
    kept = u[~u.tool_id.isin(EXCLUDED)]
    rows = table(u, "all nine tools") + table(kept, "without " + ", ".join(EXCLUDED))
    out = pd.DataFrame(rows)
    out.to_csv(VALIDATION / "V7_sensitivity.tsv", sep="\t", index=False)
    kept[kept.band != BANDS[0]][["section", "tool", "start", "displacement_um", "band", "tier"]].sort_values(["band", "section"]).to_csv(
        VALIDATION / "V7_sensitivity_placements.tsv", sep="\t", index=False)
    sys.stdout.write(out.to_string(index=False) + "\n")


if __name__ == "__main__":
    main()
