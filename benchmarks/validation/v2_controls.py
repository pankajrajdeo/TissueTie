import argparse, json, os, zlib
import numpy as np
import v3_common as C
import indep_score as I

SHIFTS = (0.0, 1.0, 2.0, 3.0, 5.0, 10.0, 20.0)
DROPOUT = (30, 60)
SPURIOUS = (30, 60)
JITTER = (1.0, 2.0)
THIN_PER_MM2 = 500.0
OPPOSING_UM = 5.0
PASS_UM = 0.5
MIN_WINDOWS = 15
PRESELECT = I.SELECT_MARGIN + 40.0


def seed(*parts):
    return zlib.crc32("|".join(str(p) for p in parts).encode())


def perturb_seg(seg, lo, hi, factor, level, sid, wi):
    rng = np.random.default_rng(seed(sid, factor, level, wi))
    inwin = I.inside(seg, lo, hi)
    n_in = int(inwin.sum())
    if factor == "dropout":
        seg = seg[rng.random(len(seg)) >= level / 100.0]
    elif factor == "jitter":
        seg = seg + rng.normal(0.0, level, seg.shape)
    elif factor == "spurious":
        extra = lo + rng.random((int(round(n_in * level / 100.0)), 2)) * (hi - lo)
        seg = np.vstack([seg, extra])
    return seg


def thin_layer(sub, lo, hi, sid, wi):
    rng = np.random.default_rng(seed(sid, "thin", wi))
    n_box = int(I.inside(sub, lo, hi).sum())
    density = n_box / ((hi[0] - lo[0]) * (hi[1] - lo[1]) / 1e6)
    keep = min(1.0, THIN_PER_MM2 / max(density, 1e-9))
    return sub[rng.random(len(sub)) < keep]


def read_config(subs, segs, corner, sid, factor, level, shift_vec, opp_boundary):
    out = []
    for wi, (sub, seg, (x0, y0)) in enumerate(zip(subs, segs, corner)):
        lo, hi = np.array([x0, y0]), np.array([x0 + I.WIN, y0 + I.WIN])
        s = perturb_seg(seg, lo, hi, factor, level, sid, wi) if factor in ("dropout", "jitter", "spurious") else seg
        seg_in = s[I.inside(s, lo, hi)] if len(s) else s
        lay = thin_layer(sub, lo, hi, sid, wi) if factor == "thin" else sub
        if factor == "opposing":
            planted = np.array([OPPOSING_UM if x0 + I.WIN / 2 < opp_boundary else -OPPOSING_UM, 0.0])
            lay = lay + np.where((lay[:, 0] < opp_boundary)[:, None], np.array([OPPOSING_UM, 0.0]), np.array([-OPPOSING_UM, 0.0]))
        else:
            planted = shift_vec
            lay = lay + shift_vec
        r = I.read_one(lay, lo, hi, seg_in)
        out.append((bool(r["read"]), np.asarray(r["vector"], float), planted))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--section", required=True)
    a = ap.parse_args()
    sid = a.section
    placed = np.load(f"{C.V23}/placed/{sid}_tissuetie.npy")
    wins = json.load(open(f"{C.CMP}/work/indep_final/{sid}_windows.json"))["windows"]
    z = np.load(f"{C.CMP}/work/indep_final/{sid}_seg_consensus.npz", allow_pickle=True)
    assert list(z["ids"]) == [w["id"] for w in wins]
    segs = [np.asarray(c, float).reshape(-1, 2) for c in z["cents"]]
    corner = [(w["x0"], w["y0"]) for w in wins]
    subs = []
    for x0, y0 in corner:
        lo, hi = np.array([x0, y0]), np.array([x0 + I.WIN, y0 + I.WIN])
        subs.append(placed[I.inside(placed, lo, hi, PRESELECT)])
    direction = C.directions(sid, 1)[0]
    centres = np.array([x0 + I.WIN / 2 for x0, _ in corner])
    boundary = float(np.median(centres))

    ref = read_config(subs, segs, corner, sid, "none", 0, np.zeros(2), boundary)
    stored = json.load(open(f"{C.CMP}/work/indep_final/{sid}_indep.json"))
    stored_n = next((r["n_read"] for r in stored if r["label"] == f"tissuetie/{C.SETTING}/A"), None)
    check = {"section": sid, "n_windows": len(wins), "reference_read": int(sum(r[0] for r in ref)), "stored_final_run_read": stored_n}
    json.dump(check, open(f"{C.V23}/out_v2/{sid}_check.json", "w"))
    print(json.dumps(check), flush=True)

    configs = [("none", 0)] + [("dropout", p) for p in DROPOUT] + [("spurious", p) for p in SPURIOUS] + [("jitter", j) for j in JITTER] + [("thin", int(THIN_PER_MM2))]
    rows = []

    def summarise(factor, level, planted_mag, res):
        scored = [(r, ref[i]) for i, r in enumerate(res) if r[0] and ref[i][0]]
        err = np.array([np.hypot(*((rf[1] - r[1]) - r[2])) for r, rf in scored])
        est = np.array([np.hypot(*(rf[1] - r[1])) for r, rf in scored])
        unreadable = int(sum(1 for r in res if not r[0]))
        if len(scored) < MIN_WINDOWS:
            status = "unreadable"
        else:
            status = "pass" if float(np.median(err)) <= PASS_UM else "fail"
        rows.append({"section": sid, "factor": factor, "factor_level": level, "planted_shift_um": planted_mag,
                     "estimated_added_shift_um": float(np.median(est)) if len(est) else "", "abs_error_um": float(np.median(err)) if len(err) else "",
                     "windows_scored": len(scored), "windows_unreadable": unreadable, "pass": status,
                     "windows_error_over_1um": int((err > 1.0).sum()) if len(err) else 0})

    for factor, level in configs:
        for s in SHIFTS:
            res = read_config(subs, segs, corner, sid, factor, level, s * direction, boundary)
            summarise(factor, level, s, res)
        print(factor, level, flush=True)
    res = read_config(subs, segs, corner, sid, "opposing", 0, np.zeros(2), boundary)
    summarise("opposing", "+-5", OPPOSING_UM, res)
    import pandas as pd
    pd.DataFrame(rows).to_csv(f"{C.V23}/out_v2/{sid}_runs.tsv", sep="\t", index=False)


if __name__ == "__main__":
    main()
