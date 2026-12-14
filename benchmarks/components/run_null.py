import json, os, sys, time, traceback
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import sections as S
import pairs as PR
import matchers as MT
import nucstats as N
import pointset as PS
import run_planted as RP

DET = "adaptive_peak"


def null_pairs():
    x = S.GSE250346_TRAIN
    out = [("GSE250346", x[i], x[(i + k) % len(x)]) for i in range(len(x)) for k in (1, 3, 5)]
    for ds, ss in S.VISIUM.items():
        out += [(ds, ss[i], ss[(i + k) % len(ss)]) for i in range(len(ss)) for k in (1, 2)]
    return out


def nucleus_tier(X_um, M, D, base, ext_b, tile=1000.0, max_windows=20):
    P = C.apply(M, X_um)
    keys, counts = np.unique(np.floor(P / tile).astype(int), axis=0, return_counts=True)
    cand = sorted([(int(c), int(k[0]), int(k[1])) for k, c in zip(keys, counts) if c >= 150 and k[0] >= 0 and k[1] >= 0 and (k[0] + 1) * tile <= ext_b[0] and (k[1] + 1) * tile <= ext_b[1]], reverse=True)[:max_windows]
    stats = [N.window_stats(P, D, (i * tile, j * tile, (i + 1) * tile, (j + 1) * tile)) for c, i, j in cand]
    agg = N.aggregate(stats)
    return (C.tier_from(agg), agg) if agg else ("pending", None)


def run(name, out):
    spec = MT.SPECS[name] if not name.startswith("pointset") else None
    done = set()
    if os.path.exists(out):
        for l in open(out):
            r = json.loads(l)
            done.add((r["dataset"], r["section_a"], r["section_b"]))
    f = open(out, "a")
    for ds, sa, sb in null_pairs():
        if (ds, sa, sb) in done:
            continue
        row = {"dataset": ds, "section_a": sa, "section_b": sb, "matcher": name}
        t0 = time.time()
        try:
            if spec is None:
                wd_a, wd_b = S.workdir(ds, sa), S.workdir(ds, sb)
                if not os.path.exists("%s/ws_%s.npy" % (wd_b, DET)) or ds != "GSE250346":
                    continue
                base, (W, H) = C.pyramid_meta(ds, sb)
                ext_b = (W * base, H * base)
                pa = C.load_json(wd_a + "/prep.json")
                ext_a = (pa["dapi_shape_hw"][1] * pa["dapi_um_per_px"], pa["dapi_shape_hw"][0] * pa["dapi_um_per_px"])
                X = np.load(wd_a + "/nuclei_um.npy").astype(np.float64)
                D = np.load("%s/ws_%s.npy" % (wd_b, DET)).astype(np.float64)
                M, info = PS.register(X, D, ext_a, ext_b)
                n = int(info["tiles"][-1][1]) if info["tiles"] else 0
                row.update({"inliers": n, "ambiguity": info["ambiguity"], "valid": bool(n >= 8)})
            else:
                w = spec.work_um or PR.work_um_for(ds, sb)
                a, ext_a = PR.load_a(ds, sa, w)
                b = PR.load_b(ds, sb, w)
                if spec.direct:
                    M, n, amb, o, nm = RP.estimate_direct(spec, a, b, w)
                else:
                    M, n, amb, o, nm = RP.estimate_points(spec, a, b, w)
                scale = float(np.sqrt(abs(np.linalg.det(M[:2, :2])))) if M is not None else None
                row.update({"inliers": n, "ambiguity": amb, "scale": scale, "valid": bool(M is not None and n >= RP.MIN_INLIERS and 0.8 < scale < 1.25)})
                if ds == "GSE250346" and M is not None:
                    wd_b = S.workdir(ds, sb)
                    if os.path.exists("%s/ws_%s.npy" % (wd_b, DET)):
                        base, (W, H) = C.pyramid_meta(ds, sb)
                        X = np.load(S.workdir(ds, sa) + "/nuclei_um.npy").astype(np.float64)
                        D = np.load("%s/ws_%s.npy" % (wd_b, DET)).astype(np.float64)
                        row["tier_if_accepted"], agg = nucleus_tier(X, M, D, base, (W * base, H * base))
                        row["excess_8um"] = agg["excess_8um"] if agg else None
            if spec is None and ds == "GSE250346":
                row["tier_if_accepted"], agg = nucleus_tier(X, M, D, base, ext_b)
                row["excess_8um"] = agg["excess_8um"] if agg else None
            row["seconds"] = time.time() - t0
        except Exception as e:
            traceback.print_exc()
            row.update({"error": repr(e)[:300], "seconds": time.time() - t0})
        f.write(json.dumps(row) + "\n")
        f.flush()
        print(name, ds, sa, sb, row.get("valid"), row.get("inliers"), row.get("tier_if_accepted"), flush=True)


if __name__ == "__main__":
    os.makedirs(S.WORK + "/null", exist_ok=True)
    run(sys.argv[1], "%s/null/%s.jsonl" % (S.WORK, sys.argv[1]))
