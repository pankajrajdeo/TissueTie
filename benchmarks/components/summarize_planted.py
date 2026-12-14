import glob, json, os, sys
import numpy as np
import pandas as pd

THR = (10.0, 25.0, 100.0)


def load(d):
    rows = []
    for f in sorted(glob.glob(d + "/*.jsonl")):
        rows += [json.loads(l) for l in open(f)]
    df = pd.DataFrame(rows)
    df["err_max_um"] = pd.to_numeric(df["err_max_um"], errors="coerce")
    df["err_centre_um"] = pd.to_numeric(df["err_centre_um"], errors="coerce")
    return df


def summarize(df, by):
    out = []
    for key, g in df.groupby(by):
        key = key if isinstance(key, tuple) else (key,)
        r = dict(zip(by, key))
        r["n"] = len(g)
        for t in THR:
            r["success_%gum" % t] = float(((g["err_max_um"] <= t) & g["err_max_um"].notna()).mean())
        r["success_centre_25um"] = float(((g["err_centre_um"] <= 25) & g["err_centre_um"].notna()).mean())
        r["median_err_max_um"] = float(g["err_max_um"].median()) if g["err_max_um"].notna().any() else None
        r["failures"] = int((g["status"] != "ok").sum())
        r["median_inliers"] = float(g["inliers"].median()) if "inliers" in g and g["inliers"].notna().any() else None
        r["share_inliers_ge30"] = float((g["inliers"] >= 30).mean()) if "inliers" in g and g["inliers"].notna().any() else None
        r["median_seconds"] = float(g["seconds"].median()) if "seconds" in g else None
        r["peak_gpu_mb"] = float(g["peak_gpu_mb"].max()) if "peak_gpu_mb" in g and g["peak_gpu_mb"].notna().any() else None
        out.append(r)
    return pd.DataFrame(out)


if __name__ == "__main__":
    d, out = sys.argv[1], sys.argv[2]
    df = load(d)
    df["set"] = df["dataset"]
    summarize(df, ["matcher", "set"]).to_csv(out + "_by_set.tsv", sep="\t", index=False, float_format="%.4g")
    summarize(df, ["matcher", "planted"]).to_csv(out + "_by_transform.tsv", sep="\t", index=False, float_format="%.4g")
    summarize(df, ["matcher"]).to_csv(out + "_overall.tsv", sep="\t", index=False, float_format="%.4g")
    df.to_csv(out + "_rows.tsv", sep="\t", index=False, float_format="%.5g")
