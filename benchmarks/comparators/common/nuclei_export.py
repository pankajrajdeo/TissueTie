import argparse, json, os
import numpy as np
import indep_score as I


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs")
    ap.add_argument("--out")
    a = ap.parse_args()
    inp = json.load(open(a.inputs))
    xy = I.nucleus_centroids(inp["native"]["xenium_dir"])
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    np.save(a.out, xy)
    print(inp["id"], len(xy))


if __name__ == "__main__":
    main()
