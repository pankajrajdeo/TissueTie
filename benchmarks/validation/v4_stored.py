import json
import sys

import numpy as np

import v4_common as C


def anchor(candidates):
    usable = [c for c in candidates if c["proposer"] == "image_features"]
    if not usable:
        return None
    return max(usable, key=lambda c: (c["evidence"]["n_inliers"], -c["evidence"]["fit_residual_p90_um"]))


def unpolished(search, start_record):
    if search is None or not search.get("kept"):
        return {"name": "start", "transform": start_record}
    hit = [c for c in search["candidates"] if c["candidate"] == search["chosen"]]
    if not hit:
        return None
    return {"name": hit[0]["candidate"], "transform": hit[0]["transform"]}


def one(section, key, planted):
    root = C.run_dir(section, planted)
    res = json.load(open(f"{root}/result.json"))
    folder = C.pair_dir(root, section)
    meas = json.load(open(f"{folder}/measurement.json"))
    pts, expect = C.truth(section, planted)
    stored_pts = np.load(f"{root}/points.npy")
    check = {"points_equal": bool(pts.shape == stored_pts.shape and np.allclose(pts, stored_pts)),
             "mapped_p90_equal": None}
    if res["status"] == "ok":
        e_full = C.S.landmark_error(np.load(f"{root}/mapped.npy"), expect)
        check["mapped_p90_equal"] = bool(abs(e_full["p90_um"] - res["p90_um"]) < 1e-6)
    ident = C.error_of({"matrix": np.eye(3).tolist()}, pts, expect)
    check["start_p90_equal"] = bool(abs(ident["p90_um"] - res["start_p90_um"]) < 1e-6)
    stages = meas.get("stages", [])
    search = meas.get("search")
    out = {"section": section, "start": key, "planted": planted, "run_dir": root, "check": check, "n_points": int(len(pts)),
           "supplied": {"median_um": res["start_median_um"], "p90_um": res["start_p90_um"],
                        "tier": (meas.get("start") or {}).get("tier", meas["tier"]), "start_tier_select": (search or {}).get("start_tier")},
           "full": {"status": res["status"], "median_um": res.get("median_um"), "p90_um": res.get("p90_um"), "tier": meas["tier"],
                    "wall_s": meas.get("wall_s"), "bench_wall_s": res["wall_s"], "proposer": meas.get("proposer"),
                    "polished": "polish" in meas.get("proposer_evidence", {})}}
    a = anchor(meas.get("candidates", []))
    if a is None:
        out["features"] = None
    else:
        out["features"] = {"name": a["name"], "transform": a["transform"], **C.error_of(a["transform"], pts, expect),
                           "n_inliers": a["evidence"]["n_inliers"],
                           "wall_s": C.stage_seconds(stages, "reference_read", "feature_match_coarse", "feature_match_fine")}
    start_record = {"matrix": np.eye(3).tolist()}
    u = unpolished(search, start_record)
    if u is None or u["transform"].get("warp"):
        out["nopolish"] = None
    else:
        polish_s = C.stage_seconds(stages, "polish")
        out["nopolish"] = {"name": u["name"], "transform": u["transform"], **C.error_of(u["transform"], pts, expect),
                           "wall_s": round(meas["wall_s"] - polish_s, 2), "polish_s": polish_s}
    return out


def main():
    rows = {}
    for key, planted, _ in C.STARTS:
        for section in C.SECTIONS:
            rows[f"{key}|{section}"] = one(section, key, planted)
    json.dump(rows, open(sys.argv[1], "w"), indent=1)
    bad = [k for k, v in rows.items() if not all(x for x in v["check"].values() if x is not None)]
    print(len(rows), "stored sections; reproduction checks failed:", bad)


if __name__ == "__main__":
    main()
