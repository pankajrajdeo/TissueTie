import json, os, re, shutil, sys, zipfile
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sections as S

SPATIAL = r"(tissue_hires_image\.png|tissue_positions(_list)?\.csv|scalefactors_json\.json)$"
SETS = {
    "S-BSST1410": {
        "archive": S.W + "/S-BSST1410/raw/hs_visium_spaceranger_output.zip",
        "pattern": lambda s: r"^%s/spatial/%s" % (re.escape(s), SPATIAL),
        "loupe_archive": S.W + "/S-BSST1410/raw/hs_image_alignment_jsons.zip",
        "loupe_member": lambda s: "image_alignment_jsons/%s.json" % s,
        "loupe_frame": "positions",
    },
    "Zenodo-14620362": {
        "archive": S.W + "/Zenodo-14620362/raw/TLS_VISIUM_USZ.zip",
        "pattern": lambda s: r"^TLS_VISIUM_USZ/10x_Visium/%s/spatial/%s" % (re.escape(s), SPATIAL),
        "loupe_archive": S.W + "/Zenodo-14620362/raw/TLS_VISIUM_USZ.zip",
        "loupe_member": lambda s: "TLS_VISIUM_USZ/tif_slides/%s_manual_loupe_alignment.json" % s,
        "loupe_frame": "pyramid",
    },
}


def read_positions(path):
    rows = []
    for l in open(path):
        p = l.strip().split(",")
        if p[0] == "barcode":
            continue
        rows.append(p)
    return {"in_tissue": np.array([int(r[1]) for r in rows]), "row": np.array([int(r[2]) for r in rows]), "col": np.array([int(r[3]) for r in rows]),
            "y": np.array([float(r[4]) for r in rows]), "x": np.array([float(r[5]) for r in rows])}


def lattice_um_per_px(pos):
    d = {(r, c): (x, y) for r, c, x, y in zip(pos["row"], pos["col"], pos["x"], pos["y"])}
    dist = [np.hypot(n[0] - x, n[1] - y) for (r, c), (x, y) in d.items() for n in [d.get((r, c + 2))] if n]
    return 100.0 / float(np.median(dist))


def run(ds, s):
    cfg = SETS[ds]
    out = S.workdir(ds, s)
    os.makedirs(out, exist_ok=True)
    rx = re.compile(cfg["pattern"](s))
    with zipfile.ZipFile(cfg["archive"]) as z:
        for i in z.infolist():
            if not i.is_dir() and rx.search(i.filename):
                with z.open(i) as f, open(os.path.join(out, os.path.basename(i.filename)), "wb") as o:
                    shutil.copyfileobj(f, o, 1 << 22)
    with zipfile.ZipFile(cfg["loupe_archive"]) as z:
        j = json.loads(z.read(cfg["loupe_member"](s)))
    posf = out + "/tissue_positions_list.csv" if os.path.exists(out + "/tissue_positions_list.csv") else out + "/tissue_positions.csv"
    pos = read_positions(posf)
    sf = json.load(open(out + "/scalefactors_json.json"))
    sc = float(sf["tissue_hires_scalef"])
    u = lattice_um_per_px(pos)
    meta = json.load(open("%s/%s/pyramids/%s.json" % (S.W, ds, s)))
    base = meta["build"]["base_um_per_px"]
    native = meta["native_um_per_px"] if "native_um_per_px" in meta else meta["declared_um_per_px"]
    adopted = json.load(open(S.transform_path(ds, s)))
    Aadopt = np.array(adopted["matrix_3x3"])
    o = j["oligo"]
    idx = {(int(e["row"]), int(e["col"])): (float(e["imageX"]), float(e["imageY"])) for e in o}
    sel = [i for i in np.where(pos["in_tissue"] == 1)[0] if (int(pos["row"][i]), int(pos["col"][i])) in idx]
    L = np.array([idx[(int(pos["row"][i]), int(pos["col"][i]))] for i in sel])
    L_um = L * (u if cfg["loupe_frame"] == "positions" else native)
    spots_px = np.stack([pos["x"][sel], pos["y"][sel]], 1)
    spots_A_um = spots_px * u
    T = np.diag([base, base, 1.0]) @ Aadopt @ np.diag([1 / u, 1 / u, 1.0])
    pred = spots_A_um @ T[:2, :2].T + T[:2, 2]
    d = np.linalg.norm(pred - L_um, axis=1)
    np.savez(out + "/independent.npz", spots_A_um=spots_A_um, independent_B_um=L_um, adopted_B_um=pred)
    json.dump({"dataset": ds, "section": s, "lattice_um_per_px": u, "hires_scalef": sc, "hires_um_per_px": u / sc, "pyramid_base_um_per_px": base, "pyramid_native_um_per_px": native,
               "truth_A_um_to_B_um": T.tolist(), "n_spots_independent": int(len(sel)), "adopted_vs_independent_um_median": float(np.median(d)), "adopted_vs_independent_um_p90": float(np.percentile(d, 90)),
               "independent_source": cfg["loupe_member"](s), "independent_frame": cfg["loupe_frame"],
               "stored_loupe_vs_registered_um_median": adopted.get("loupe_vs_registered_um_median")}, open(out + "/prep.json", "w"), indent=1)
    print(ds, s, "adopted vs independent median um", float(np.median(d)), "stored", adopted.get("loupe_vs_registered_um_median"))


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
