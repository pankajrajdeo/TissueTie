import argparse, json, os, sys
import numpy as np
import v3_common as C
import indep_score as I


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--section", required=True)
    a = ap.parse_args()
    sid = a.section
    nuclei = np.load(f"{C.V23}/nuclei/{sid}.npy")
    inp = json.load(open(C.inputs_path(sid)))
    os.makedirs(f"{C.V23}/placed", exist_ok=True)
    rec = {"section": sid, "n_nuclei": int(len(nuclei)), "placements": {}}
    shipped = I.shipped_transform(inp)
    np.save(f"{C.V23}/placed/{sid}_explorer.npy", shipped(nuclei))
    rec["placements"]["explorer"] = {"how": "shipped matrix or landmark fit as the final run read it", "mapping": "exact" if shipped.tree is None else "surrogate"}
    for name, tool in (("tissuetie", "tissuetie"), ("histoalign", "histoalign")):
        setting = C.SETTING if tool == "tissuetie" else "default"
        rdir = C.run_dir(sid, tool, setting)
        if not os.path.exists(rdir + "/result.json"):
            rec["placements"][name] = {"how": "no stored result", "mapping": None}
            continue
        T, how, mapping = I.tool_transform(rdir, tool, len(nuclei))
        if T is None:
            rec["placements"][name] = {"how": how, "mapping": None}
            continue
        np.save(f"{C.V23}/placed/{sid}_{name}.npy", T(nuclei))
        rec["placements"][name] = {"how": how, "mapping": mapping}
    json.dump(rec, open(f"{C.V23}/placed/{sid}_placements.json", "w"), indent=1)
    print(json.dumps(rec))


if __name__ == "__main__":
    main()
