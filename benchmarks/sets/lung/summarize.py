import json
import re
import sys
from pathlib import Path

import pandas as pd


def error_um(line):
    m = re.search(r", ([0-9.]+) um on tissue", line or "")
    return float(m.group(1)) if m else None


def shares(value):
    if isinstance(value, dict):
        return value.get("nucleus_level"), value.get("tissue_level")
    return value, value


def rows(results: Path) -> pd.DataFrame:
    out = []
    for f in sorted(results.glob("*/*/*/result.json")):
        r = json.loads(f.read_text())
        a, c, k, rec = r.get("align", {}), r.get("check", {}), r.get("comparison", {}), r.get("record") or {}
        pn, pt = shares(rec.get("passed_share"))
        bc = k.get("best_candidate_in_search") or {}
        out.append({
            "set": r["set"], "section": r["section"], "variant": r["variant"], "dropped": ",".join(r["dropped"]), "renamed": r.get("rename_workaround"),
            "gunzip": r.get("gunzip_workaround"), "extra": r["extra_flags"], "expected": r["expected"], "exit": a.get("exit_status"),
            "tool_tier": rec.get("tier") or a.get("tier"), "tool_status": rec.get("status"), "proposed_unverified": rec.get("proposed_unverified"),
            "tool_error_um": error_um(a.get("verdict")), "proposer": rec.get("proposer"), "route": rec.get("route"),
            "covered_share": rec.get("covered_share"), "passed_nucleus_level": pn, "passed_tissue_level": pt, "n_windows": rec.get("n_windows"),
            "n_measured": rec.get("n_measured"), "n_inconclusive": rec.get("n_inconclusive"), "reason": rec.get("reason"),
            "handmade_tier": r["handmade_tier"], "handmade_stated_um": r["handmade_residual_um"], "check_tier": c.get("tier"),
            "check_error_um": error_um(c.get("verdict")), "check_exit": c.get("exit_status"),
            "median_um": k.get("distance_median_um"), "p90_um": k.get("distance_p90_um"), "max_um": k.get("distance_max_um"),
            "limit_um": k.get("same_placement_limit_um"), "same_placement": k.get("same_placement"),
            "rotation_diff_deg": k.get("rotation_difference_deg"), "scale_ratio": k.get("scale_ratio_tool_over_handmade"),
            "mirror_agrees": k.get("mirror_agrees"), "best_candidate": bc.get("candidate"), "best_candidate_p90_um": bc.get("distance_p90_um"),
            "align_wall_s": a.get("wall_s"), "align_rss_mb": a.get("peak_rss_mb"), "check_wall_s": c.get("wall_s"),
            "prepare_wall_s": r["prepare"]["wall_s"], "verdict": a.get("verdict"), "stderr_tail": (a.get("stderr") or "")[-300:],
            "comparison_error": r.get("comparison_error") or r.get("handmade_read_error"),
        })
    return pd.DataFrame(out)


def main() -> None:
    results = Path(sys.argv[1])
    df = rows(results)
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else results / "summary.tsv"
    df.to_csv(out, sep="\t", index=False)
    show = ["set", "section", "variant", "exit", "tool_tier", "tool_error_um", "covered_share", "passed_nucleus_level", "passed_tissue_level",
            "check_tier", "median_um", "p90_um", "same_placement", "align_wall_s", "align_rss_mb"]
    print(df[show].to_string())


if __name__ == "__main__":
    main()
