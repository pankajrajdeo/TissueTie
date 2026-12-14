import argparse, json, os, resource, socket, subprocess, sys, threading, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import geom as G
import score as S

TT = "<work>"
WORK = TT + "/comparators/work"
TOOLS = os.path.join(os.path.dirname(HERE), "tools")
VENV = {"cv_sift": "cmp_cv", "palom": "cmp_palom", "elastix": "cmp_wsireg", "wsireg": "cmp_wsireg", "valis": "cmp_valis", "histoalign": "ha", "histology_align": "cmp_hista", "accredit": "cmp_accredit", "pharaoh": "cmp_pharaoh", "vendor": "cmp_cv", "tissuetie": "tt_pkg_50f744c"}


MEM_LIMIT_KB = 32 * 1000 * 1000
WALL_LIMIT_S = float(os.environ.get('RUN_WALL_LIMIT_S') or ('7200' if sys.argv[1:2] == ['elastix'] else '3600'))


def group_rss_kb(pg):
    tot = 0
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/stat") as f:
                st = f.read().rsplit(")", 1)[1].split()
            if int(st[3]) != pg:
                continue
            with open(f"/proc/{d}/status") as f:
                for line in f:
                    if line.startswith("VmRSS:"):
                        tot += int(line.split()[1])
                        break
        except (OSError, IndexError, ValueError):
            continue
    return tot


def cpu_model():
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return None


def reference_points(inp):
    ref = inp["reference"]
    if ref["kind"] == "landmarks":
        return np.asarray(ref["layer_um"], float), np.asarray(ref["image_um"], float)
    z = np.load(ref["points_npz"])
    return z["layer_um"], z["image_um"]


def build_chain(inp, planted, start):
    layer, exp = reference_points(inp)
    he_ext = inp["image_extent_um"]
    if start == "B":
        base, T = G.coarse_base(layer, exp, he_ext)
        P = G.Planted(planted, he_ext, seed=0)
        return G.Chain(base, P, he_ext), layer, exp, T
    P = G.Planted(planted, inp["layer_extent_um"], seed=0)
    return G.Chain(None, P, inp["layer_extent_um"]), layer, exp, None


def make_planted_inputs(inp, chain, start, planted, out):
    import tifffile
    d = dict(inp)
    if start == "A" and planted == "none":
        return d
    a = tifffile.imread(inp["mol"])
    w_src = inp["mol_px_um"]
    w_out = inp["he_px_um"][0] if start == "B" else inp["mol_px_um"][0]
    b = chain.warp_image(a, w_src, w_out)
    p = os.path.join(out, "mol_planted.tif")
    tifffile.imwrite(p, b, photometric="rgb" if b.ndim == 3 else "minisblack", compression="zlib", tile=(512, 512))
    d["mol"] = p
    d["mol_shape_hw"] = list(b.shape[:2])
    px = [w_out, w_out] if start == "B" else list(inp["mol_px_um"])
    d["mol_px_um"] = px
    d["layer_extent_um"] = [b.shape[1] * px[0], b.shape[0] * px[1]]
    d["start"] = start
    d["orig_layer_extent_um"] = inp["layer_extent_um"]
    d["base_um"] = None if chain.base is None else chain.base.tolist()
    d["planted"] = planted
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tool")
    ap.add_argument("inputs")
    ap.add_argument("--setting", default="default")
    ap.add_argument("--planted", default="none")
    ap.add_argument("--start", default="A", choices=("A", "B"))
    ap.add_argument("--planted_side", default="layer", choices=("layer", "he"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--skip_existing", action="store_true")
    a = ap.parse_args()
    if a.skip_existing and os.path.exists(a.out + "/result.json"):
        print("result.json present, not rerun:", a.out)
        return
    os.makedirs(a.out, exist_ok=True)
    inp = json.load(open(a.inputs))
    if a.planted_side == "he":
        layer0, exp0 = reference_points(inp)
        P = G.Planted(a.planted, inp["image_extent_um"], seed=0)
        off, (cw, ch) = G.he_canvas(P, inp["image_extent_um"])
        newp = P.forward(exp0) - off
        keep = P.keep(exp0) & (newp[:, 0] >= 0) & (newp[:, 0] < cw) & (newp[:, 1] >= 0) & (newp[:, 1] < ch)
        layer, expect = layer0[keep], newp[keep]
        pts = layer
        inp_run = dict(inp)
        inp_run["planted_he"] = a.planted
    else:
        chain, layer0, exp0, T_fit = build_chain(inp, a.planted, a.start)
        keep = np.ones(len(layer0), bool) if (a.start == "A" and a.planted == "none") else chain.keep(layer0)
        layer, expect = layer0[keep], exp0[keep]
        pts = chain.forward(layer)
        inp_run = make_planted_inputs(inp, chain, a.start, a.planted, a.out)
    n_bench, extra = len(pts), None
    nuc_f = f"{WORK}/nuclei/{inp['id']}.npy"
    if os.environ.get("SCORE_NUCLEI") == "1" and a.planted == "none" and a.start == "A" and a.planted_side == "layer" and os.path.exists(nuc_f):
        extra = np.load(nuc_f)
        pts = np.vstack([pts, extra])
    np.save(a.out + "/points.npy", pts)
    np.save(a.out + "/layer_raw.npy", layer)
    json.dump(inp_run, open(a.out + "/inputs_run.json", "w"))
    venv = "tt_pkg_" + a.setting[1:] if a.tool == "tissuetie" and a.setting.startswith("c") else VENV[a.tool]
    py = f"{TT}/venvs/{venv}/bin/python"
    cmd = [py, f"{TOOLS}/{a.tool}/run.py", "--inputs", a.out + "/inputs_run.json", "--points", a.out + "/points.npy", "--out", a.out, "--setting", a.setting]
    for f in ("raw.json", "mapped.npy", "mapped_aux.npy", "mapped_scoring.npy"):
        if os.path.exists(f"{a.out}/{f}"):
            os.remove(f"{a.out}/{f}")
    t0 = time.perf_counter()
    so, se = open(a.out + "/tool.out", "wb"), open(a.out + "/tool.err", "wb")
    proc = subprocess.Popen(cmd, stdout=so, stderr=se, start_new_session=True, env=dict(os.environ, OMP_NUM_THREADS="8", OPENBLAS_NUM_THREADS="8", MKL_NUM_THREADS="8"))
    pg = proc.pid
    peak = {"kb": 0, "killed": False}
    stop = threading.Event()

    def watch():
        while not stop.is_set():
            tot = group_rss_kb(pg)
            peak["kb"] = max(peak["kb"], tot)
            if tot > MEM_LIMIT_KB and not peak["killed"]:
                peak["killed"] = True
                try:
                    os.killpg(pg, 9)
                except ProcessLookupError:
                    pass
            if time.perf_counter() - t0 > WALL_LIMIT_S and not peak["killed"]:
                peak["killed"] = True
                peak["timeout"] = True
                try:
                    os.killpg(pg, 9)
                except ProcessLookupError:
                    pass
            stop.wait(0.5)

    th = threading.Thread(target=watch, daemon=True)
    th.start()
    _, status, usage = os.wait4(proc.pid, 0)
    stop.set()
    th.join()
    wall = time.perf_counter() - t0
    code = os.waitstatus_to_exitcode(status)
    err = open(a.out + "/tool.err", errors="replace").read().strip().splitlines()
    res = {"tool": a.tool, "setting": a.setting, "planted": a.planted, "planted_side": a.planted_side, "start": a.start, "section": inp["id"], "set": inp["set"], "wall_s": round(wall, 1), "peak_rss_mb": round(max(usage.ru_maxrss, peak["kb"]) / 1024, 1), "n_cpu": 8, "host": socket.gethostname(), "cpu_model": cpu_model(), "exit": code, "n_points": int(len(expect)), "w_um": inp["w_um"]}
    raw = None
    if os.path.exists(a.out + "/raw.json"):
        raw = json.load(open(a.out + "/raw.json"))
    mapped = None
    M_um = None
    if code == 0 and raw and raw.get("status", "ok") == "ok":
        res["status"] = "ok"
        res["manual_steps"] = raw.get("manual_steps", 0)
        if raw.get("prep_s"):
            res["prep_s"] = raw["prep_s"]
            res["wall_incl_prep_s"] = res["wall_s"]
            res["wall_s"] = round(max(wall - raw["prep_s"], 0.0), 1)
        res["notes"] = raw.get("notes", "")
        if "matrix_px" in raw and raw["matrix_px"] is not None:
            M_um = G.px_to_um(np.asarray(raw["matrix_px"], float), inp_run["mol_px_um"], inp_run["he_px_um"])
        elif "matrix_um" in raw and raw["matrix_um"] is not None:
            M_um = G.to3(np.asarray(raw["matrix_um"], float))
        if os.path.exists(a.out + "/mapped.npy"):
            mapped = np.load(a.out + "/mapped.npy")
            res["nonrigid"] = bool(raw.get("nonrigid", True))
        elif M_um is not None:
            mapped = G.apply(M_um, pts)
        if extra is not None and mapped is not None and len(mapped) == n_bench + len(extra):
            np.save(a.out + "/mapped_scoring.npy", mapped[n_bench:])
            mapped = mapped[:n_bench]
            if os.path.exists(a.out + "/mapped.npy"):
                np.save(a.out + "/mapped.npy", mapped)
            res["n_nuclei_mapped"] = int(len(extra))
        if M_um is not None:
            res["matrix_um"] = M_um.tolist()
        if mapped is None:
            res["status"] = "failed"
            res["error"] = "the tool returned no transform"
    elif raw and raw.get("status") == "not_applicable":
        res["status"] = "not_applicable"
        res["error"] = raw.get("reason", "")
    else:
        res["status"] = "failed"
        res["error"] = (err[-1] if err else f"exit {code}")[:300]
        if peak.get("timeout"):
            res["error"] = os.environ.get("RUN_WALL_REASON") or f"exceeded the stated {WALL_LIMIT_S / 3600:g} h wall limit; killed, scored at the starting error"
        elif peak["killed"]:
            res["error"] = f"exceeded the 32 GB memory limit (peak {peak['kb'] / 1e6:.1f} GB); killed"
    ident = G.apply(np.eye(3), pts)
    start = S.landmark_error(ident, expect)
    res["start_median_um"], res["start_p90_um"] = start["median_um"], start["p90_um"]
    if res["status"] == "ok":
        e = S.landmark_error(mapped, expect)
        res["median_um"], res["p90_um"], res["max_um"] = e["median_um"], e["p90_um"], e["max_um"]
        res["per_point_um"] = e["per_point_um"] if inp["reference"]["kind"] == "landmarks" else None
        if os.path.exists(a.out + "/mapped_aux.npy"):
            ea = S.landmark_error(np.load(a.out + "/mapped_aux.npy"), expect)
            res["aux_median_um"], res["aux_p90_um"] = ea["median_um"], ea["p90_um"]
    elif res["status"] == "failed":
        res["median_um"], res["p90_um"], res["max_um"] = start["median_um"], start["p90_um"], start["max_um"]
        res["scored_at_start"] = True
    json.dump(res, open(a.out + "/result.json", "w"), indent=1)
    print(json.dumps({k: res.get(k) for k in ("tool", "section", "planted", "status", "median_um", "p90_um", "wall_s", "peak_rss_mb", "error")}))


if __name__ == "__main__":
    main()
