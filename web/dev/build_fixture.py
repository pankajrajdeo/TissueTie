import json
import math
import os
import random
import shutil
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")

LIMITS = {"nucleus_um": 3.0, "tissue_um": 28.0, "region_um": 100.0}

PROPOSER_LABELS = {
    "supplied": "Supplied alignment, measured",
    "image_features": "Matched image features",
    "footprint": "Tissue outline",
    "nucleus_density": "Nucleus density",
}

LAYERS = {
    "Visium spots": ("visium_spots", "spot", "visium", "Visium spots", 55.0),
    "Visium HD 2 um bins": ("visium_hd_bins", "bin", "visium_hd", "Visium HD 2 um bins", 2.0),
    "Xenium cells": ("xenium_cells", "cell", "xenium", "Xenium cells", 0.0),
    "Xenium counts h5ad": ("xenium_counts_table", "cell", "cell_table", "Xenium cell counts table", 0.0),
}


def write_jpeg(im, path, long_side, quality):
    w, h = im.size
    k = min(1.0, long_side / max(w, h))
    out = im.convert("RGB").resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    out.save(path, "JPEG", quality=quality, optimize=True)
    return out.size


LISTED = [
    ("listed-01", "visium_spots", "tissue_verified", 3.4, "verified"),
    ("listed-02", "visium_spots", "tissue_verified", 5.1, "verified"),
    ("listed-03", "visium_spots", "tissue_verified", 7.8, "verified"),
    ("listed-04", "visium_spots", "tissue_verified", 2.2, "accepted"),
    ("listed-05", "visium_spots", "tissue_verified", 11.6, "verified"),
    ("listed-06", "visium_spots", "tissue_verified", 24.9, "marginal"),
    ("listed-07", "visium_spots", "pending", 41.0, "no_tier"),
    ("listed-08", "visium_hd_bins", "tissue_verified", 4.3, "verified"),
    ("listed-09", "xenium_cells", "tissue_verified", 6.2, "verified"),
    ("listed-10", "xenium_cells", "pending", 140.0, "disagree"),
    ("listed-11", "xenium_counts_table", "pending", None, "not_measured"),
    ("listed-12", "visium_spots", "pending", 112.0, "pending"),
]
LISTED_LAYERS = {
    "visium_spots": ("Visium spots", "spot", "visium", 55.0),
    "visium_hd_bins": ("Visium HD 2 um bins", "bin", "visium_hd", 2.0),
    "xenium_cells": ("Xenium cells", "cell", "xenium", 0.0),
    "xenium_counts_table": ("Xenium cell counts table", "cell", "cell_table", 0.0),
}
LISTED_REASONS = {
    "no_tier": [{"code": "pending", "text": "The error on unseen tissue is 41.0 um, above the 28 um tissue limit, so the measurement earned no tier."}],
    "marginal": [{"code": "marginal", "text": "The error is close to the tissue limit, so a person should look."}],
    "disagree": [{"code": "pending", "text": "The independent registration disagrees with the supplied positions by about 140 um."},
                 {"code": "checks_disagree", "text": "An independent check disagrees with this placement."}],
    "not_measured": [{"code": "not_measured", "text": "No error was measured for this section, so it has no tier."}],
    "pending": [{"code": "pending", "text": "No measurement passed the limits."}],
}
LISTED_NOTE = "A generated tissue picture stands in for the section; it is not an image of any real slide."


def build_listed():
    rng = random.Random(20261210)
    out = []
    for i, (section, layer, tier, residual, kind) in enumerate(LISTED):
        label, unit, platform, diameter = LISTED_LAYERS[layer]
        key = section
        reasons = list(LISTED_REASONS.get(kind, []))
        status = "verified" if tier == "tissue_verified" and not reasons else "needs_review"
        image = None
        thumbnail = False
        notes = []
        if i % 2 == 0:
            nrng = np.random.default_rng(100 + i)
            mask = make_mask(nrng)
            pic, _ = make_picture(nrng, mask, 2500)
            size = write_jpeg(pic, os.path.join(DATA, "images", key + ".jpg"), 1400, 72)
            write_jpeg(pic, os.path.join(DATA, "thumbs", key + ".jpg"), 320, 70)
            image = {"width": size[0], "height": size[1], "um_per_px": round(W * UM / size[0], 4), "tile_size": max(size), "levels": 1, "displayable": True}
            thumbnail = True
            notes.append(LISTED_NOTE)
        else:
            notes.append("No picture of this section is available in the fixture.")
        notes.append("The numbers of this listed section are generated, not measured, and it has no molecular points.")
        measured = residual is not None
        proposer = "image_features" if kind != "disagree" else "supplied"
        n_unseen = 0 if not measured else rng.randint(800, 6000)
        matrix = similarity(1.0 + rng.uniform(-0.01, 0.01), rng.uniform(-1.0, 1.0), rng.uniform(-400, 400), rng.uniform(-400, 400))
        fitted = None if not measured else round(residual * rng.uniform(0.8, 1.1), 4)
        cross = []
        if kind == "disagree":
            cross.append({"id": "independent_registration", "label": "Independent registration (nuclei to haematoxylin) vs supplied frame",
                          "value_um": 140.0, "limit_um": 10.0, "flag": True, "note": "The independent registration does not confirm the supplied frame."})
        if section == "listed-03":
            cross.append({"id": "loupe", "label": "Loupe alignment file vs this placement", "value_um": 6.5, "limit_um": 25.0, "flag": False,
                          "note": "Median distance between the manual Loupe placement and the registered placement of the same spots."})
        out.append({
            "key": key, "section": section, "layer": layer, "layer_label": label, "subject": f"synthetic-{i % 4 + 1}",
            "group": "listed-set-A" if i < 6 else "listed-set-B", "unit": unit, "platform": platform, "diameter_um": diameter,
            "n_points": rng.randint(900, 9000), "tier": tier, "residual_um": residual, "fitted_um": fitted, "proposer": proposer,
            "proposer_label": PROPOSER_LABELS[proposer], "source": "supplied" if proposer == "supplied" else "proposed", "kind": "affine",
            "status": "accepted" if kind == "accepted" else status, "reasons": reasons,
            "matrix": [[round(v, 8) for v in row] for row in matrix],
            "residual": {"unseen_um": residual, "fitted_um": fitted, "n_unseen": n_unseen, "n_fitted": rng.randint(1000, 9000) if measured else 0,
                         "windows_unseen": 0, "null_um": None, "basis": "generated" if measured else "not measured"},
            "start": None,
            "candidates": [{"id": proposer, "proposer": proposer, "label": PROPOSER_LABELS[proposer], "tier": tier, "fitted_um": fitted,
                            "unseen_um": residual, "n_unseen": n_unseen, "chosen": True, "beat_start": None,
                            "note": "Kept: this is the placement stored for the section." if measured else "Kept as recorded; no error was measured."}],
            "cross_checks": cross, "image": image, "thumbnail": thumbnail, "notes": notes,
            "measured_at": "2026-12-10T00:00:00Z", "decision": None, "changed_at": None,
        })
    accepted = next(o for o in out if o["status"] == "accepted")
    accepted["decision"] = {"by": "fixture user", "at": "2026-12-10T09:15:00Z", "note": None}
    accepted["changed_at"] = "2026-12-10T09:15:00Z"
    flagged = next(o for o in out if o["section"] == "listed-10")
    flagged["status"] = "flagged"
    flagged["decision"] = {"by": "fixture user", "at": "2026-12-10T15:40:00Z", "note": "Check this one against the raw image."}
    flagged["changed_at"] = "2026-12-10T15:40:00Z"
    return out


def compose(a, b):
    return [
        [a[0][0] * b[0][0] + a[0][1] * b[1][0], a[0][0] * b[0][1] + a[0][1] * b[1][1], a[0][0] * b[0][2] + a[0][1] * b[1][2] + a[0][2]],
        [a[1][0] * b[0][0] + a[1][1] * b[1][0], a[1][0] * b[0][1] + a[1][1] * b[1][1], a[1][0] * b[0][2] + a[1][1] * b[1][2] + a[1][2]],
    ]


def inverse(m):
    det = m[0][0] * m[1][1] - m[0][1] * m[1][0]
    a, b, c, d = m[1][1] / det, -m[0][1] / det, -m[1][0] / det, m[0][0] / det
    return [[a, b, -(a * m[0][2] + b * m[1][2])], [c, d, -(c * m[0][2] + d * m[1][2])]]


def similarity(scale, deg, tx, ty):
    t = math.radians(deg)
    return [[scale * math.cos(t), -scale * math.sin(t), tx], [scale * math.sin(t), scale * math.cos(t), ty]]


def about(centre, deg, tx, ty):
    c = [[1, 0, centre[0]], [0, 1, centre[1]]]
    ci = [[1, 0, -centre[0]], [0, 1, -centre[1]]]
    return compose([[1, 0, tx], [0, 1, ty]], compose(c, compose(similarity(1.0, deg, 0, 0), ci)))


def mirror(cx):
    return [[-1.0, 0.0, 2.0 * cx], [0.0, 1.0, 0.0]]


def smooth_noise(rng, w, h, cell, passes=1):
    small = rng.random((h // cell + 2, w // cell + 2)).astype(np.float32)
    im = Image.fromarray((small * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    return np.asarray(im, dtype=np.float32) / 255.0


W, H, UM, TILE, LEVELS = 2048, 1536, 2.0, 256, 4


def make_mask(rng):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    cx, cy = W * 0.5 + rng.uniform(-60, 60), H * 0.5 + rng.uniform(-40, 40)
    ang = np.arctan2(yy - cy, xx - cx)
    r = np.hypot((xx - cx) / (W * 0.38), (yy - cy) / (H * 0.36))
    bound = np.ones_like(r)
    for k in range(2, 7):
        bound += rng.uniform(0.04, 0.12) / (k * 0.5) * np.cos(k * ang + rng.uniform(0, 6.28))
    mask = r < bound
    lx, ly = cx + rng.uniform(-420, -300), cy + rng.uniform(180, 300)
    mask |= (((xx - lx) / 210) ** 2 + ((yy - ly) / 150) ** 2) < 1
    for _ in range(5):
        hx, hy = rng.uniform(W * 0.3, W * 0.7), rng.uniform(H * 0.3, H * 0.7)
        a, b = rng.uniform(18, 60), rng.uniform(14, 40)
        mask &= ~((((xx - hx) / a) ** 2 + ((yy - hy) / b) ** 2) < 1)
    im = Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(3))
    return np.asarray(im) > 127


def make_picture(rng, mask, n_nuclei):
    n1 = smooth_noise(rng, W, H, 160)
    n2 = smooth_noise(rng, W, H, 48)
    n3 = smooth_noise(rng, W, H, 70)
    fibre = np.asarray(Image.fromarray((rng.random((H // 3, W // 40)) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), dtype=np.float32) / 255.0
    base = np.array([236, 168, 198], dtype=np.float32)
    img = np.empty((H, W, 3), dtype=np.float32)
    tone = 1.0 + 0.10 * (n1 - 0.5) + 0.08 * (n2 - 0.5) + 0.05 * (fibre - 0.5)
    for c in range(3):
        img[:, :, c] = base[c] * tone
    lumen = np.clip((n3 - 0.58) * 6.0, 0, 1)
    lumen_colour = np.array([249, 236, 243], dtype=np.float32)
    for c in range(3):
        img[:, :, c] = img[:, :, c] * (1 - lumen) + lumen_colour[c] * lumen
    edge = np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(5)), dtype=np.float32) / 255.0
    img[:, :, 0] *= 1 - 0.10 * (1 - edge) * mask
    img[:, :, 1] *= 1 - 0.18 * (1 - edge) * mask
    for c in range(3):
        img[:, :, c] = np.where(mask, img[:, :, c], 254.0)
    density = 0.35 + 0.65 * n1
    cand = rng.random((n_nuclei * 4, 2)) * np.array([W, H])
    xi = np.clip(cand[:, 0].astype(int), 0, W - 1)
    yi = np.clip(cand[:, 1].astype(int), 0, H - 1)
    ok = mask[yi, xi] & (lumen[yi, xi] < 0.5) & (rng.random(len(cand)) < density[yi, xi])
    cand = cand[ok]
    cell = 5
    ids = (cand[:, 0] // cell).astype(int) * 10000 + (cand[:, 1] // cell).astype(int)
    _, first = np.unique(ids, return_index=True)
    pts = cand[np.sort(first)]
    rng.shuffle(pts)
    pts = pts[:n_nuclei]
    pic = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    dr = ImageDraw.Draw(pic)
    for x, y in pts:
        rr = rng.uniform(2.0, 3.4)
        dr.ellipse([x - rr, y - rr * 0.8, x + rr, y + rr * 0.8], fill=(86, 52, 128))
    pic = pic.filter(ImageFilter.GaussianBlur(0.6))
    return pic, pts


def write_pyramid(pic, out_dir, quality=70):
    for z in range(LEVELS):
        k = 2 ** (LEVELS - 1 - z)
        w, h = pic.size[0] // k, pic.size[1] // k
        lvl = pic if k == 1 else pic.resize((w, h), Image.LANCZOS)
        for x in range(0, math.ceil(w / TILE)):
            for y in range(0, math.ceil(h / TILE)):
                tile = lvl.crop((x * TILE, y * TILE, min(w, (x + 1) * TILE), min(h, (y + 1) * TILE)))
                p = os.path.join(out_dir, str(z), str(x), f"{y}.jpg")
                os.makedirs(os.path.dirname(p), exist_ok=True)
                tile.save(p, "JPEG", quality=quality, optimize=True)


def reference_picture(scene, stored, truth):
    to_ref = compose(truth, inverse(stored))
    k = 1.0 / UM
    a, b, tx = to_ref[0][0], to_ref[0][1], to_ref[0][2] * k
    c, d, ty = to_ref[1][0], to_ref[1][1], to_ref[1][2] * k
    grey = scene.convert("L").filter(ImageFilter.GaussianBlur(2.2))
    arr = np.clip((np.asarray(grey, dtype=np.float32) / 255.0 - 0.55) * 2.4 + 0.55, 0, 1)
    tinted = np.stack([arr * 0.62 + 0.30, arr * 0.74 + 0.24, arr * 0.92 + 0.08], axis=2)
    tinted = Image.fromarray(np.clip(tinted * 255, 0, 255).astype(np.uint8))
    return tinted.transform((W, H), Image.AFFINE, (a, b, tx, c, d, ty), resample=Image.BILINEAR, fillcolor=(255, 255, 255))


def lattice(truth, mask):
    inv = inverse(truth)
    corners = [(0, 0), (W * UM, 0), (0, H * UM), (W * UM, H * UM)]
    lc = [(inv[0][0] * x + inv[0][1] * y + inv[0][2], inv[1][0] * x + inv[1][1] * y + inv[1][2]) for x, y in corners]
    x0, x1 = min(p[0] for p in lc), max(p[0] for p in lc)
    y0, y1 = min(p[1] for p in lc), max(p[1] for p in lc)
    row_h = 100.0 * math.sqrt(3) / 2.0
    pts = []
    j = 0
    y = y0
    while y <= y1:
        x = x0 + (50.0 if j % 2 else 0.0)
        while x <= x1:
            tx = truth[0][0] * x + truth[0][1] * y + truth[0][2]
            ty = truth[1][0] * x + truth[1][1] * y + truth[1][2]
            px, py = int(tx / UM), int(ty / UM)
            if 0 <= px < W and 0 <= py < H and mask[max(0, py - 4):py + 5, max(0, px - 4):px + 5].all():
                pts.append((x, y))
            x += 100.0
        y += row_h
        j += 1
    return np.array(pts, dtype=np.float32)


def apply(m, x, y):
    return m[0][0] * x + m[0][1] * y + m[0][2], m[1][0] * x + m[1][1] * y + m[1][2]


def draw_picture(pic, layer_pts, stored, path):
    im = pic.resize((640, 480), Image.LANCZOS).convert("RGB")
    dr = ImageDraw.Draw(im)
    k = 640.0 / (W * UM)
    for x, y in layer_pts:
        tx, ty = apply(stored, float(x), float(y))
        r = 27.5 * k
        dr.ellipse([tx * k - r, ty * k - r, tx * k + r, ty * k + r], outline=(200, 0, 120), width=1)
    dr.rectangle([0, 0, 360, 16], fill=(255, 255, 255))
    dr.text((4, 2), "Spots under the stored placement", fill=(30, 30, 30))
    im.quantize(48).save(path, "PNG", optimize=True)


def matrix_json(m):
    return [[round(float(v), 8) for v in row] for row in m]


def build_synthetic():
    specs = [
        dict(key="synthetic-visium-ok", kind="visium", seed=11, truth=similarity(1.018, 1.4, -260.0, 340.0), n_nuclei=5200),
        dict(key="synthetic-visium-shifted", kind="visium", seed=12, truth=similarity(0.992, -0.9, 410.0, -150.0), n_nuclei=4800),
        dict(key="synthetic-xenium-cells", kind="xenium", seed=13, truth=similarity(1.0, 0.7, -120.0, 220.0), n_nuclei=6400),
        dict(key="synthetic-xenium-flipped", kind="xenium", seed=14, truth=similarity(1.006, -1.6, 300.0, 90.0), n_nuclei=5400),
    ]
    out = []
    for s in specs:
        rng = np.random.default_rng(s["seed"])
        mask = make_mask(rng)
        pic, nuclei = make_picture(rng, mask, s["n_nuclei"])
        truth = s["truth"]
        if s["kind"] == "visium":
            layer = lattice(truth, mask)
        else:
            tissue = nuclei * UM + rng.uniform(-0.4, 0.4, nuclei.shape)
            inv = inverse(truth)
            lx = inv[0][0] * tissue[:, 0] + inv[0][1] * tissue[:, 1] + inv[0][2]
            ly = inv[1][0] * tissue[:, 0] + inv[1][1] * tissue[:, 1] + inv[1][2]
            layer = np.stack([lx, ly], axis=1).astype(np.float32)
        tx, ty = apply(truth, layer[:, 0].astype(np.float64), layer[:, 1].astype(np.float64))
        centre = (float(tx.mean()), float(ty.mean()))
        key = s["key"]
        write_pyramid(pic, os.path.join(DATA, "tiles", key, "tissue"))
        thumb_dir = os.path.join(DATA, "thumbs")
        write_jpeg(pic, os.path.join(thumb_dir, key + ".jpg"), 320, 70)
        os.makedirs(os.path.join(DATA, "synthetic"), exist_ok=True)
        with open(os.path.join(DATA, "synthetic", key + ".points.bin"), "wb") as fh:
            fh.write(layer[:, 0].astype("<f4").tobytes())
            fh.write(layer[:, 1].astype("<f4").tobytes())

        def err(deg, dx, dy):
            return compose(about(centre, deg, dx, dy), truth)

        meta = {
            "key": key,
            "kind": s["kind"],
            "n": int(len(layer)),
            "centre_true": list(centre),
            "truth": matrix_json(truth),
            "image": {"width": W, "height": H, "um_per_px": UM, "tile_size": TILE, "levels": LEVELS, "displayable": True},
            "reference": None,
            "picture": False,
        }
        if key == "synthetic-visium-ok":
            stored = err(0.0, 1.1, 1.0)
            cands = [
                dict(id="supplied", proposer="supplied", matrix=stored, chosen=True, note="Kept: this is the supplied alignment."),
                dict(id="image_features", proposer="image_features", matrix=err(0.2, 4.0, -3.0), chosen=False, note="Dropped: a larger error than the supplied alignment."),
            ]
            extra = [dict(id="nucleus_density", proposer="nucleus_density", matrix=err(0.0, -1.4, 1.2), improves=False)]
            meta["reference"] = {"label": "Space Ranger image", "dirs": {"initial": "reference"}}
            ref = reference_picture(pic, stored, truth)
            write_pyramid(ref, os.path.join(DATA, "tiles", key, "reference"), 62)
            meta["picture"] = True
            draw_picture(pic, layer, stored, os.path.join(DATA, "synthetic", key + ".picture.png"))
        elif key == "synthetic-visium-shifted":
            stored = err(0.6, 11.0, 8.6)
            cands = [
                dict(id="supplied", proposer="supplied", matrix=stored, chosen=True, note="Kept: this is the supplied alignment; no other way of aligning did better."),
                dict(id="image_features", proposer="image_features", matrix=err(0.0, 22.0, -24.0), chosen=False, note="Dropped: a larger error than the supplied alignment."),
                dict(id="footprint", proposer="footprint", matrix=err(-0.4, -31.0, 35.0), chosen=False, note="Dropped: a larger error than the supplied alignment."),
            ]
            improved = err(0.0, 0.8, -0.6)
            extra = [dict(id="nucleus_density", proposer="nucleus_density", matrix=improved, improves=True)]
            meta["reference"] = {"label": "Space Ranger image", "dirs": {"initial": "reference", "improved": "reference_improved"}}
            write_pyramid(reference_picture(pic, stored, truth), os.path.join(DATA, "tiles", key, "reference"), 62)
            write_pyramid(reference_picture(pic, improved, truth), os.path.join(DATA, "tiles", key, "reference_improved"), 62)
            meta["picture"] = True
            draw_picture(pic, layer, stored, os.path.join(DATA, "synthetic", key + ".picture.png"))
        elif key == "synthetic-xenium-cells":
            stored = err(0.0, 3.0, 4.0)
            cands = [
                dict(id="supplied", proposer="supplied", matrix=stored, chosen=True, note="Kept: this is the supplied alignment."),
                dict(id="image_features", proposer="image_features", matrix=err(0.1, -6.0, 7.0), chosen=False, note="Dropped: a larger error than the supplied alignment."),
            ]
            extra = [dict(id="nucleus_density", proposer="nucleus_density", matrix=err(0.0, 6.0, -2.5), improves=False)]
        else:
            stored = compose(mirror(centre[0]), truth)
            cands = [dict(id="supplied", proposer="supplied", matrix=stored, chosen=True, note="Kept: nothing else was tried yet.")]
            extra = [
                dict(id="image_features", proposer="image_features", matrix=err(0.0, 410.0, -120.0), improves=False),
                dict(id="footprint", proposer="footprint", matrix=err(0.0, -230.0, 95.0), improves=False),
                dict(id="nucleus_density", proposer="nucleus_density", matrix=err(0.0, 160.0, 140.0), improves=False),
            ]
        meta["stored"] = matrix_json(stored)
        meta["candidates"] = [dict(c, matrix=matrix_json(c["matrix"])) for c in cands]
        meta["extra"] = [dict(c, matrix=matrix_json(c["matrix"])) for c in extra]
        out.append(meta)
        with open(os.path.join(DATA, "synthetic", key + ".json"), "w") as fh:
            json.dump(meta, fh, indent=1)
            fh.write("\n")
    return out


def main():
    for sub in ("images", "thumbs", "tiles", "synthetic"):
        shutil.rmtree(os.path.join(DATA, sub), ignore_errors=True)
    os.makedirs(DATA, exist_ok=True)
    listed = build_listed()
    with open(os.path.join(DATA, "listed_sections.json"), "w") as fh:
        json.dump(listed, fh, indent=1)
        fh.write("\n")
    synth = build_synthetic()
    print(f"listed pairs {len(listed)}, synthetic pairs {len(synth)}")
    tiers = {}
    for o in listed:
        tiers[o["tier"]] = tiers.get(o["tier"], 0) + 1
    print("listed tiers", tiers)


if __name__ == "__main__":
    sys.exit(main())
