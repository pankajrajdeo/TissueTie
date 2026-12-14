import csv
import json
import os
import sys

TOOLS = [("wsireg", "wsireg"), ("elastix", "elastix"), ("valis", "VALIS")]
SETTINGS = ["default", "recommended"]
PLANTED = [("rot30", "Rotate 30"), ("scale1.1", "Scale 1.1"), ("none", "None (control)")]
THRESHOLD_UM = 5.0
COLUMNS = ["tool", "setting", "section", "planted_transform", "recovered_error_p90_um", "recovered_error_median_um", "start_error_p90_um",
           "correct_recovery", "status", "error_text", "wall_s", "stage_error_p90_um", "note"]


def main():
    root, out = sys.argv[1], sys.argv[2]
    rows = []
    for tool, display in TOOLS:
        for setting in SETTINGS:
            for planted, label in PLANTED:
                path = f"{root}/{tool}/{setting}/{planted}/heart/result.json"
                if not os.path.exists(path):
                    rows.append({"tool": display, "setting": setting, "section": "heart", "planted_transform": label, "status": "missing"})
                    continue
                r = json.load(open(path))
                ok = r["status"] == "ok"
                lost = f"{root}/../lost/{tool}_{setting}_{planted}_heart/result.json"
                note = ""
                if os.path.exists(lost):
                    first = json.load(open(lost))
                    note = "the first run was lost to infrastructure and is replaced by one rerun: " + first.get("error", "")[:160]
                rows.append({"tool": display, "setting": setting, "section": "heart", "planted_transform": label,
                             "recovered_error_p90_um": round(r["p90_um"], 3) if ok else "",
                             "recovered_error_median_um": round(r["median_um"], 3) if ok else "",
                             "start_error_p90_um": round(r["start_p90_um"], 1),
                             "correct_recovery": str(r["p90_um"] <= THRESHOLD_UM).lower() if ok else "false",
                             "status": r["status"], "error_text": "" if ok else r.get("error", ""), "wall_s": r["wall_s"],
                             "stage_error_p90_um": round(r["aux_p90_um"], 3) if ok and r.get("aux_p90_um") is not None else "", "note": note})
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    print(len(rows), "rows")


if __name__ == "__main__":
    main()
