import argparse
import glob
import json
import os
import random
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v1_section as S

N_INFORMATIVE = 10
N_TOTAL = 20


def load(pattern):
    return [json.loads(line) for path in sorted(glob.glob(pattern)) for line in open(path)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sections", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows = [ln.split() for ln in open(a.sections) if ln.strip()]
    for r in rows:
        S.SECTION_SET[r[0]] = r[1]
    main_rows = {(r["section"], r["corruption"], r["level"]): r for r in load(f"{a.out}/*_main.jsonl")}
    sweep = [r for r in load(f"{a.out}/*_sweep.jsonl") if r["status"] == "ok" and (r["section"], r["corruption"], r["level"]) in main_rows
             and main_rows[(r["section"], r["corruption"], r["level"])]["status"] == "ok"]
    target = f"{a.out}/parity.jsonl"
    done = {(r["section"], r["corruption"], r["level"], r["limit_kind"], r["limit"]) for r in load(target)} if os.path.exists(target) else set()
    rng = random.Random(1)
    differs = [r for r in sweep if r["inproc"]["tier"] != main_rows[(r["section"], r["corruption"], r["level"])]["cli"]["tier"]]
    same = [r for r in sweep if r not in differs]
    pick = rng.sample(differs, min(N_INFORMATIVE, len(differs)))
    pick += rng.sample(same, min(N_TOTAL - len(pick), len(same)))
    by_section = {}
    for r in pick:
        by_section.setdefault(r["section"], []).append(r)
    for section, items in sorted(by_section.items()):
        work = f"{S.V1}/work/{section}_parity"
        os.makedirs(work, exist_ok=True)
        sec = S.Section(section, S.SECTION_SET[section])
        ctx = S.Context(sec, work)
        for r in items:
            key = (r["section"], r["corruption"], r["level"], r["limit_kind"], r["limit"])
            if key in done:
                continue
            info = S.build(ctx, r["corruption"], r["level"], work)
            cli = S.run_cli(sec, info, [(r["limit_kind"], r["limit"])])
            row = {"section": section, "corruption": r["corruption"], "level": r["level"], "limit_kind": r["limit_kind"], "limit": r["limit"],
                   "cli_tier": cli["tier"], "cli_statistic": cli["statistic"], "cli_exit": cli["exit"], "cli_wall_s": cli["wall_s"],
                   "sweep_tier": r["inproc"]["tier"], "sweep_statistic": r["inproc"]["residual_um"],
                   "default_tier": main_rows[(section, r["corruption"], r["level"])]["cli"]["tier"],
                   "informative": r in differs}
            with open(target, "a") as f:
                f.write(json.dumps(row) + "\n")
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
