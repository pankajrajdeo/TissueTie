import argparse
import json
import os
import shutil
import sys
import time
from dataclasses import replace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v1_section as S

S.V1 = "<work>/validation/V11"
S.inputs_of = lambda section, set_name: json.load(open(f"{S.run_dir(section, set_name)}/inputs_run.json"))
LIMITS = [2.0, 2.5, 3.0, 3.5, 4.0]
SHARES = [0.85, 0.90, 0.95]
DEFAULT = [(3.0, 0.90)]
RECORDS = {"colon_cancer": [("rotation", "30"), ("scale", "30")]}


def check(ctx, info, limit, share):
    from tissuetie import cli, workflow

    settings = replace(cli._settings([f"limits.nucleus_um={limit}", "limits.tissue_um=28"]), passed_share_min=share)
    ctx.captured.clear()
    t0 = time.perf_counter()
    r = workflow.check_pair(info["record"], molecular=str(info["bundle"]), image=ctx.sec.he, settings=settings,
                            um_per_px=ctx.sec.um, section=ctx.sec.id, seed=0, log=lambda m: None)
    res = (ctx.captured.get("outcome") or {}).get("result") or {}
    m = res.get("measurement") or {}
    passed = m.get("passed_share") or {}
    unc = res.get("uncertainty") or {}
    interval = unc.get("p90_interval_um") or [None, None]
    return {"tier": r["tier"], "statistic": None if r["residual_um"] is None else f"{r['residual_um']:.2f}",
            "residual_um": r["residual_um"], "passed_nucleus": passed.get("nucleus_level"),
            "passed_tissue": passed.get("tissue_level"), "covered_share": m.get("covered_share"),
            "largest_unread_share": m.get("largest_unread_share"), "n_measured": m.get("n_measured"),
            "n_windows": m.get("n_windows"), "marginal": res.get("marginal"), "p90_upper_um": interval[1],
            "measurement_reason": m.get("reason"), "notes": r["notes"], "wall_s": round(time.perf_counter() - t0, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--section", required=True)
    ap.add_argument("--sections", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--default_only", action="store_true")
    a = ap.parse_args()
    rows = [ln.split() for ln in open(a.sections) if ln.strip()]
    set_name = {r[0]: r[1] for r in rows}[a.section]
    os.makedirs(a.out, exist_ok=True)
    path = f"{a.out}/{a.section}.jsonl"
    done = {(r["kind"], r["level"], r["limit"], r["share"]) for r in map(json.loads, open(path))} if os.path.exists(path) else set()
    work = f"{S.V1}/work/{a.section}"
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    from tissuetie import memory, threads

    memory.tune()
    threads.configure("8")
    sec = S.Section(a.section, set_name)
    ctx = S.Context(sec, work)
    S.enable_cache()
    cells = DEFAULT if a.default_only else [(l, s) for l in LIMITS for s in SHARES]
    for kind, level in [("translation", "0")] + ([] if a.default_only else RECORDS.get(a.section, [])):
        info = S.build(ctx, kind, level, work)
        for limit, share in cells:
            if (kind, level, limit, share) in done:
                continue
            row = {"section": a.section, "record": "stored_start_A" if kind == "translation" else f"{kind}_{level}",
                   "kind": kind, "level": level, "limit": limit, "share": share,
                   "planted_added_p90_um": info["added_p90"]}
            try:
                row.update(check(ctx, info, limit, share))
                row["status"] = "ok"
            except Exception as exc:
                row["status"] = "failed"
                row["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
            with open(path, "a") as f:
                f.write(json.dumps(row) + "\n")
    shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
