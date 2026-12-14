import argparse
import json
import os
import sys

CMP = os.environ.get("CMP", "<work>/comparators")
HERE = os.path.dirname(os.path.abspath(__file__))
for d in (f"{CMP}/code/common", os.path.join(HERE, "..", "comparators", "common")):
    if os.path.exists(f"{d}/indep_score.py"):
        sys.path.insert(0, d)
        break
import indep_score as I

CAP = 600


def parse():
    ap = argparse.ArgumentParser()
    ap.add_argument("--section", required=True)
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--nwin", type=int, default=CAP)
    ap.add_argument("--count_only", action="store_true")
    return ap.parse_known_args()


def main():
    a, rest = parse()
    original = I.choose_windows

    def choose(inp, shipped, nuclei):
        I.NWIN = 10 ** 9
        every = original(inp, shipped, nuclei)
        I.NWIN = a.nwin
        chosen = original(inp, shipped, nuclei) if len(every) > a.nwin else every
        json.dump({"section": a.section, "candidate_windows": len(every), "window_cap": a.nwin, "windows_drawn": len(chosen)}, open(f"{a.out}/{a.section}_candidates.json", "w"), indent=1)
        return chosen

    I.choose_windows = choose
    os.makedirs(a.out, exist_ok=True)
    if a.count_only:
        inp = json.load(open(a.inputs))
        nuclei = I.nucleus_centroids(inp["native"]["xenium_dir"])
        shipped = I.shipped_transform(inp)
        wins = I.frozen_windows(inp, shipped, nuclei, f"{a.out}/{a.section}_windows.json")
        print(json.dumps({"section": a.section, "windows_drawn": len(wins)}))
        return
    sys.argv = [sys.argv[0], "--section", a.section, "--inputs", a.inputs, "--out", a.out] + rest
    I.main()


if __name__ == "__main__":
    main()
