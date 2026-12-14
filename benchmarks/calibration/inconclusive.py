"""What an inconclusive report window is, on stored LungChat sections read through the read-only adapters (cell and nucleus
positions only, never expression; the tissue store is never written). One CSV row per report window and one contact sheet
per section. Run from LungChat's root: LUNGCHAT_DATA_ROOT=$PWD/.build-data/data_root LUNGCHAT_DEPLOYMENT=lungmap
PYTHONPATH=src:src/api:<TissueTie>/src python <TissueTie>/benchmarks/calibration/inconclusive.py --out DIR --frames DIR
[--sections layer/section ...]"""
import argparse
import csv
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).parent))
from real_sections import _context  # noqa: E402

from tissuetie import align  # noqa: E402
from tissuetie.offsets import (INCONCLUSIVE, MEASURED, NEIGHBOUR_RADIUS_UM, NOT_MEASURABLE, SEARCH_UM, Tile, _agreement,  # noqa: E402
                               _peak, _refine, _surface, neighbour_reference, peak_ratio)
from tissuetie.propose.nucleus_density import REPORT, WINDOW_UM, _he_nuclei  # noqa: E402
from tissuetie.pyramid import open_pyramid  # noqa: E402
from tissuetie.settings import Settings  # noqa: E402
from tissuetie.stain import hed  # noqa: E402
from tissuetie.tissue import TissueMask  # noqa: E402

SECTIONS = ("xenium/VUILD78LA", "xenium/VUILD78MA", "xenium/VUILD102LA", "xenium/VUHD069", "xenium/VUILD105MA2",
            "xenium/VUHD095")
WIDE_UM = 100.0
SHEET_INCONCLUSIVE, SHEET_MEASURED, TILE_PX = 16, 8, 400
STATES = {NOT_MEASURABLE: "not_measurable", INCONCLUSIVE: "inconclusive", MEASURED: "measured"}


def _tiles(pyr, pts, unit_windows, margin):
    out = []
    for x0, y0 in unit_windows:
        sel = (np.floor(pts / WINDOW_UM).astype(int) == [round(x0 / WINDOW_UM), round(y0 / WINDOW_UM)]).all(axis=1)
        out.append((_he_nuclei(pyr, x0, y0, margin), pts[sel], x0, y0))
    return out


def _crop_measures(pyr, x0, y0):
    img = pyr.read_um(x0, y0, WINDOW_UM, WINDOW_UM, 320, 320)
    white = img.min(axis=-1) > 215
    grey = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    od = hed(img)[..., 0]
    tissue = ~white
    return {"white_share": round(float(white.mean()), 3), "laplacian_var": round(float(cv2.Laplacian(grey, cv2.CV_64F).var()), 1),
            "hema_od": round(float(od[tissue].mean()), 4) if tissue.any() else 0.0}


def _agree(tiles, o, gate):
    a = _agreement([Tile(t[0], t[1]) for t in tiles], np.asarray(o, float), gate, SEARCH_UM, full=True)
    return round(a["matched_share"], 3), round(a["null_share"], 3), bool(a["ok"])


def section_table(key, frames):
    layer_id, sid = key.split("/")
    ctx = _context(layer_id, sid, frames)
    mask = TissueMask.load(ctx["tissue"])
    pts = np.asarray(ctx["nuclei"] if ctx["nuclei"] is not None else ctx["cells"], float)
    rows, units_tiles = [], {}
    with open_pyramid(ctx["image"]) as pyr:
        windows = align.tissue_windows(mask, REPORT)
        recs = align.window_records(pyr, pts, windows)
        units = recs["units"]
        centres = np.array([np.mean([np.array(w) + WINDOW_UM / 2 for w in u["windows"]], axis=0) for u in units], float)
        st = np.array([u["state"] for u in units], int)
        off = np.array([u["offset"] if u["state"] == MEASURED else (np.nan, np.nan) for u in units], float).reshape(-1, 2)
        ref = neighbour_reference(centres, off, st == MEASURED)
        for ui, u in enumerate(units):
            tiles = _tiles(pyr, pts, u["windows"], SEARCH_UM)
            n_pts, n_nuc = sum(len(t[1]) for t in tiles), sum(len(t[0]) for t in tiles)
            row = {"unit": ui, "pool_size": len(u["windows"]), "state": STATES[u["state"]],
                   "resolved_by_neighbours": bool(u.get("resolved_by_neighbours")), "reason": u.get("reason", ""),
                   "n_points": n_pts, "peak_ratio": u.get("peak_ratio"), "peak_z": u.get("peak_z")}
            if n_pts and n_nuc:
                surf = _surface(tiles, SEARCH_UM, SEARCH_UM)
                dx, dy = _peak(surf, int(SEARCH_UM))
                row |= {"peak_dx": round(dx, 2), "peak_dy": round(dy, 2), "peak_ratio": round(peak_ratio(surf, (dx, dy)), 3),
                        "peak_z": round(float((surf.max() - surf.mean()) / (surf.std() + 1e-9)), 2)}
                best = (dx, dy) if u["state"] != MEASURED else u["offset"]
                row["matched_best_g4"], row["chance_best_g4"], row["ok_best_g4"] = _agree(tiles, best, 4.0)
                refined = _refine([Tile(t[0], t[1]) for t in tiles], np.array(best), 12.0)
                row["matched_best_g12"], row["chance_best_g12"], row["ok_best_g12"] = _agree(tiles, refined, 12.0)
                wide = _tiles(pyr, pts, u["windows"], WIDE_UM)
                ws = _surface(wide, WIDE_UM, WIDE_UM)
                wx, wy = _peak(ws, int(WIDE_UM))
                row |= {"wide_dx": round(wx, 1), "wide_dy": round(wy, 1), "wide_len": round(float(np.hypot(wx, wy)), 1),
                        "wide_z": round(float((ws.max() - ws.mean()) / (ws.std() + 1e-9)), 2)}
            m = ref["median"][ui]
            row["n_neighbours"] = int(ref["count"][ui])
            if not np.isnan(m).any() and n_pts and n_nuc:
                row["nb_dx"], row["nb_dy"] = round(float(m[0]), 2), round(float(m[1]), 2)
                row["matched_nb_g4"], row["chance_nb_g4"], row["ok_nb_g4"] = _agree(tiles, m, 4.0)
                row["matched_nb_g12"], row["chance_nb_g12"], row["ok_nb_g12"] = _agree(tiles, m, 12.0)
            row["n_nuclei_margin"] = n_nuc
            row["ratio_nuclei_to_points"] = round(n_nuc / max(n_pts, 1), 2)
            for j, (x0, y0) in enumerate(u["windows"]):
                nuc_j = tiles[j][0]
                inside = ((nuc_j >= [x0, y0]) & (nuc_j < [x0 + WINDOW_UM, y0 + WINDOW_UM])).all(axis=1)
                rows.append({"section": key, "x": int(round(x0 / WINDOW_UM)), "y": int(round(y0 / WINDOW_UM)), **row,
                             "n_points_window": len(tiles[j][1]), "n_nuclei_window": int(inside.sum()),
                             **_crop_measures(pyr, x0, y0)})
    return rows, (ctx, pts, units, recs)


def sheet(key, rows, pts, ctx, out, rng):
    pick_i = [r for r in rows if r["state"] == "inconclusive" and not r["resolved_by_neighbours"]]
    pick_m = [r for r in rows if r["state"] == "measured"]
    pi = [pick_i[k] for k in rng.permutation(len(pick_i))[:SHEET_INCONCLUSIVE]]
    pm = [pick_m[k] for k in rng.permutation(len(pick_m))[:SHEET_MEASURED]]
    tiles = pi + pm
    cols = 6
    capt = 44
    nrow = int(np.ceil(len(tiles) / cols))
    canvas = Image.new("RGB", (cols * TILE_PX, nrow * (TILE_PX + capt)), (255, 255, 255))
    font = ImageFont.load_default(size=13)
    s = TILE_PX / WINDOW_UM
    with open_pyramid(ctx["image"]) as pyr:
        for k, r in enumerate(tiles):
            x0, y0 = r["x"] * WINDOW_UM, r["y"] * WINDOW_UM
            img = Image.fromarray(pyr.read_um(x0, y0, WINDOW_UM, WINDOW_UM, TILE_PX, TILE_PX))
            d = ImageDraw.Draw(img)
            sel = ((pts >= [x0, y0]) & (pts < [x0 + WINDOW_UM, y0 + WINDOW_UM])).all(axis=1)
            for px, py in (pts[sel] - [x0, y0]) * s:
                d.ellipse([px - 8, py - 8, px + 8, py + 8], outline=(0, 255, 0), width=1)
            nuc = _he_nuclei(pyr, x0, y0, 0.0)
            for px, py in (nuc[(nuc >= [x0, y0]).all(axis=1) & (nuc < [x0 + WINDOW_UM, y0 + WINDOW_UM]).all(axis=1)] - [x0, y0]) * s:
                d.ellipse([px - 2, py - 2, px + 2, py + 2], fill=(255, 230, 0))
            c, rr = k % cols, k // cols
            colour = (0, 120, 0) if r["state"] == "measured" else (200, 0, 0)
            d.rectangle([0, 0, TILE_PX - 1, TILE_PX - 1], outline=colour, width=3)
            canvas.paste(img, (c * TILE_PX, rr * (TILE_PX + capt)))
            cd = ImageDraw.Draw(canvas)
            off = f"off {r['peak_dx']:+.1f},{r['peak_dy']:+.1f}" if r.get("peak_dx") is not None else ""
            cd.text((c * TILE_PX + 4, rr * (TILE_PX + capt) + TILE_PX + 2),
                    f"({r['x']},{r['y']}) {r['state']} pool{r['pool_size']} pts {r['n_points']} nuc {r['n_nuclei_margin']}",
                    fill=colour, font=font)
            cd.text((c * TILE_PX + 4, rr * (TILE_PX + capt) + TILE_PX + 22),
                    f"{off} z {r.get('peak_z')} pr {r.get('peak_ratio')} m {r.get('matched_best_g12')}/{r.get('chance_best_g12')}",
                    fill=(0, 0, 0), font=font)
    path = out / f"{key.replace('/', '_')}_contact.jpg"
    canvas.save(path, quality=85)
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--frames", required=True)
    ap.add_argument("--sections", nargs="*", default=list(SECTIONS))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for key in a.sections:
        rows, (ctx, pts, units, recs) = section_table(key, a.frames)
        fields = list(dict.fromkeys(k for r in rows for k in r))
        with open(out / f"{key.replace('/', '_')}.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        path = sheet(key, rows, pts, ctx, out, np.random.default_rng(20261212))
        n = {s: sum(r["state"] == s for r in rows) for s in STATES.values()}
        print(key, n, path, flush=True)


if __name__ == "__main__":
    main()
