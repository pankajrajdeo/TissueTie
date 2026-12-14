import json
from pathlib import Path

import numpy as np
import pandas as pd

from .propose import readers
from . import __version__
from .hints import install_hint
from .transforms import apply_transform, record_of

COORDINATE_CONVENTION = ("pixel-edge: the origin is the top left corner of the top left pixel of the image's level 0, x runs to the "
                         "right and y downwards, an integer coordinate is the top left corner of a pixel, pixel i spans i to i+1 "
                         "and its centre is i+0.5; micrometres are the pixel coordinate times the pixel size")
EXPLORER_CONVENTION = (COORDINATE_CONVENTION + ". The matrix is written with this convention on both images. Xenium Explorer's own "
                       "convention was not measured; if its integer coordinate were a pixel's centre the translation would change "
                       "by 0.5 (I - A) pixels, A being the matrix's linear part, which is about 0.1 micrometre for a Xenium and H&E pair")
SPOT_DIAMETER_UM = 55.0


def plain(v):
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.floating):
        return float(v)
    if isinstance(v, np.ndarray):
        return v.tolist()
    if isinstance(v, np.bool_):
        return bool(v)
    return str(v)


def explorer_matrix(rec: dict, he_um_per_px: float, fixed_um_per_px: float) -> np.ndarray:
    """The Xenium Explorer alignment matrix: H&E pixels to Xenium pixels, the direction its own files have."""
    m = np.asarray(rec["matrix"], float)
    if m.shape == (2, 3):
        m = np.vstack([m, [0, 0, 1]])
    return np.diag([1 / fixed_um_per_px, 1 / fixed_um_per_px, 1.0]) @ np.linalg.inv(m) @ np.diag([he_um_per_px, he_um_per_px, 1.0])


def write_section(out: Path, layer: str, section: str, stored: dict, *, he_um_per_px, fixed_um_per_px: float | None,
                  log=print) -> list[Path]:
    """One JSON for a stored frame, and for an affine frame the Xenium Explorer alignment CSV (H&E pixels to fixed-image
    pixels) when the fixed image's pixel size is known. HE_UM_PER_PX is the H&E pixel size or a function that gives it."""
    folder = Path(out) / layer
    folder.mkdir(parents=True, exist_ok=True)
    doc = {k: v for k, v in dict(stored).items() if k not in ("candidates", "proposer_evidence")}
    rec = record_of(stored)
    doc["transform_record"] = rec
    written = [folder / f"{section}.json"]
    written[0].write_text(json.dumps(doc, indent=1, default=plain))
    if rec.get("warp"):
        log(f"{layer}/{section}: a warp has no Explorer alignment matrix; the JSON holds the full record")
    elif not fixed_um_per_px:
        log(f"{layer}/{section}: the fixed image's pixel size is unknown (--fixed-um-per-px or the layer's "
            "reference_um_per_px); no Explorer CSV")
    else:
        he_um = he_um_per_px() if callable(he_um_per_px) else he_um_per_px
        px = explorer_matrix(rec, he_um, fixed_um_per_px)
        path = folder / f"{section}_imagealignment.csv"
        readers.write_explorer_matrix(path, px)
        written.append(path)
    return written


def alignment_payload(found: dict, m: dict, src: str) -> dict:
    first, result, kept = found["first"], found["result"], found["transform"]
    out = {"source": found["source"]}
    if found["search"] is not None:
        out["search"] = found["search"]
    if found["kept"]:
        out["start"] = {**record_of(m), "source": src,
                        **{k: first.get(k) for k in ("tier", "residual_p90_um", "landmarks", "censored", "marginal",
                                                      "uncertainty", "measurement")}}
    if "qc_image" in found:
        out["qc_image"] = found["qc_image"]
    out.update(record_of(kept), kind="warp" if record_of(kept).get("warp") else "affine")
    out.update({k: result.get(k) for k in ("residual_p90_um", "n_landmarks", "landmarks", "censored", "nucleus",
                                           "cells", "tissue", "marginal", "uncertainty", "measurement", "reason")})
    tr = result["tier"]
    out.update(tier=tr, status="aligned" if tr in ("nucleus_verified", "tissue_verified") else "pending",
               proposer=found["proposer"], reference_image=found["reference_image"], keypoints=found["keypoints"],
               cross_checks=found["cross_checks"], needs_review=found["needs_review"],
               candidates=found["candidates"], proposer_evidence=found["evidence"], notes=found["notes"])
    return out


class ExportError(ValueError):
    pass


def layer_points(root: Path, pair: dict, doc: dict):
    from .inputs import InputError, read_molecular

    molecular = pair.get("molecular")
    if not molecular or not Path(molecular).exists():
        raise ExportError(f"{pair['section']}/{pair['layer']}: the molecular data {molecular} is no longer there, and the points "
                          "are not stored in the project. Put the files back where project.json says, or open the project from "
                          "a place where that path exists.")
    try:
        mol = read_molecular(molecular, platform=pair.get("platform_declared"), reference_um_per_px=pair.get("reference_um_per_px_declared"),
                             unit=pair.get("unit_declared"), pairing=pair.get("pairing_declared"), table_name=pair.get("table_declared"),
                             scalefactors_file=pair.get("scalefactors_file"), coordinate_um_per_px=pair.get("coordinate_um_per_px_declared"),
                             bin_size_um=pair.get("bin_size_declared"))
    except (InputError, ValueError, OSError) as exc:
        raise ExportError(f"{pair['section']}/{pair['layer']}: the molecular data cannot be read again ({' '.join(str(exc).split())[:200]}). "
                          "Put the files back where project.json says.") from None
    if len(mol.xy) != pair.get("n_points"):
        raise ExportError(f"{pair['section']}/{pair['layer']}: the molecular data now holds {len(mol.xy)} points and the project "
                          f"recorded {pair.get('n_points')}. Use the files the section was aligned from.")
    ids = mol.ids if mol.ids is not None and len(set(mol.ids)) == len(mol.ids) else [str(i) for i in range(len(mol.xy))]
    return mol, ids, apply_transform(record_of(doc), mol.xy)


def _info(pair: dict, doc: dict, tier: str) -> dict:
    return {"section": pair["section"], "layer": pair["layer"], "tier": tier, "measured_tier": doc.get("tier"),
            "residual_um": doc.get("residual_um"), "tissuetie_version": __version__, "he_um_per_px": pair["he_um_per_px"],
            "coordinate_convention": COORDINATE_CONVENTION}


def _states(root: Path, pair: dict, tissue_um: np.ndarray) -> list[str]:
    from .apply import window_states

    return window_states(Path(root) / "sections" / pair["section"] / pair["layer"], tissue_um)[0]


def _spot_diameter_px(mol, tissue_px: np.ndarray, he_um: float) -> tuple[float, str]:
    if mol.platform == "visium":
        return SPOT_DIAMETER_UM / he_um, f"{SPOT_DIAMETER_UM:g} micrometres, the Visium spot diameter"
    from scipy.spatial import cKDTree

    if len(tissue_px) < 2:
        return 1.0, "one point"
    d = cKDTree(tissue_px).query(tissue_px, k=2)[0][:, 1]
    return float(np.median(d)), "the median distance to the nearest neighbour"


def write_anndata(root: Path, path: Path, pair: dict, doc: dict, tier: str, image_shown: bool) -> Path:
    try:
        import anndata
    except ImportError:
        raise ExportError("anndata is not installed, so the AnnData file cannot be written. Install it with "
                          f"{install_hint('anndata')}.") from None
    mol, ids, tissue_um = layer_points(root, pair, doc)
    he_um = float(pair["he_um_per_px"])
    px = tissue_um / he_um
    adata = anndata.AnnData(obs=pd.DataFrame({"window_state": _states(root, pair, tissue_um)}, index=pd.Index(ids, name=None)))
    adata.obsm["spatial"], adata.obsm["spatial_um"], adata.obsm["spatial_layer"] = px, tissue_um, mol.xy
    diameter, basis = _spot_diameter_px(mol, px, he_um)
    block = {"scalefactors": {"spot_diameter_fullres": diameter}, "metadata": {}}
    info = _info(pair, doc, tier)
    if image_shown:
        from .propose.readers import read_image

        image, reduction = read_image(Path(pair["tissue_image"]), 2000)
        block["images"] = {"hires": image}
        block["scalefactors"]["tissue_hires_scalef"] = 1.0 / reduction
        info["image_reduction"] = float(reduction)
    else:
        info["image"] = "not stored: the project's data-use terms forbid showing the image"
    adata.uns["spatial"] = {pair["section"]: block}
    adata.uns["tissuetie"] = {**info, "spot_diameter_basis": basis, "obsm_spatial": "level 0 pixels of the tissue image",
                              "obsm_spatial_um": "micrometres in the tissue image's frame", "obsm_spatial_layer": "the layer's own frame"}
    adata.write_h5ad(path)
    return path


def write_geojson(root: Path, path: Path, pair: dict, doc: dict, tier: str) -> Path:
    mol, ids, tissue_um = layer_points(root, pair, doc)
    px = tissue_um / float(pair["he_um_per_px"])
    states = _states(root, pair, tissue_um)
    features = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(float(x), 3), round(float(y), 3)]},
                 "properties": {"id": i, "window_state": st}} for i, (x, y), st in zip(ids, px, states)]
    path.write_text(json.dumps({"type": "FeatureCollection", "tissuetie": _info(pair, doc, tier), "features": features}))
    return path


IMAGE_AXES = {"YXS": ("y", "x", "c"), "YXC": ("y", "x", "c"), "CYX": ("c", "y", "x"), "SYX": ("c", "y", "x"), "YX": ("y", "x")}
LAYER_SYSTEM, TISSUE_SYSTEM = "layer_um", "tissue_um"


def _image_levels(path: Path):
    import dask.array as da
    import tifffile
    import zarr

    if path.suffix.lower() in (".tif", ".tiff", ".btf"):
        tif = tifffile.TiffFile(path)
        axes = IMAGE_AXES.get(tif.series[0].axes)
        if axes is None:
            tif.close()
            raise ExportError(f"{path.name}: the image's axes {tif.series[0].axes} are not ones the SpatialData export places. Convert the "
                              "image to an RGB OME-TIFF or a PNG.")
        return da.from_zarr(zarr.open(tif.series[0].aszarr(level=0), mode="r")), axes, tif
    from PIL import Image

    with Image.open(path) as img:
        array = np.asarray(img.convert("RGB"))
    return da.from_array(array, chunks=(1024, 1024, 3)), ("y", "x", "c"), None


def write_spatialdata(root: Path, path: Path, pair: dict, doc: dict, tier: str, image_shown: bool) -> Path:
    try:
        from spatialdata import SpatialData
        from spatialdata.models import Image2DModel, PointsModel, ShapesModel
        from spatialdata.transformations import Affine, Identity, Scale
    except ImportError:
        raise ExportError("spatialdata is not installed, so the SpatialData object cannot be written. Install it with "
                          f"{install_hint('spatialdata')}.") from None
    mol, ids, tissue_um = layer_points(root, pair, doc)
    he_um = float(pair["he_um_per_px"])
    warped = bool(doc.get("warp"))
    if warped:
        frame, xy = {TISSUE_SYSTEM: Identity()}, tissue_um
    else:
        matrix = np.vstack([np.asarray(doc["matrix"], float), [0, 0, 1]])
        frame, xy = {LAYER_SYSTEM: Identity(), TISSUE_SYSTEM: Affine(matrix, input_axes=("x", "y"), output_axes=("x", "y"))}, mol.xy
    table = pd.DataFrame({"x": xy[:, 0], "y": xy[:, 1], "id": ids, "window_state": _states(root, pair, tissue_um)})
    points = {"points": PointsModel.parse(table, transformations=frame)}
    shapes = {}
    if mol.unit in ("spots", "bins"):
        diameter, _ = _spot_diameter_px(mol, tissue_um, 1.0)
        shapes["discs"] = ShapesModel.parse(xy, geometry=0, radius=diameter / 2, transformations=frame)
    info = {**_info(pair, doc, tier), "points": "x and y are the layer's own micrometres; the transformation to tissue_um is the stored "
            "affine" if not warped else "x and y are tissue_um: the stored warp was applied, so no matrix exists",
            "image": "level 0 of the tissue image in its own pixels, with a scale to tissue_um"}
    images, held = {}, None
    if image_shown:
        data, dims, held = _image_levels(Path(pair["tissue_image"]))
        images["he"] = Image2DModel.parse(data, dims=dims, scale_factors=[2, 2, 2],
                                          transformations={TISSUE_SYSTEM: Scale([he_um, he_um], axes=("x", "y"))})
    else:
        info["image"] = "not stored: the project's data-use terms forbid showing the image"
    try:
        sdata = SpatialData(images=images, points=points, shapes=shapes)
        sdata.attrs["tissuetie"] = info
        sdata.write(path, overwrite=True)
    finally:
        if held is not None:
            held.close()
    return path
