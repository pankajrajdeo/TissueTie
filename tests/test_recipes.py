import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import docblocks
import tissuetie
from recipes_project import build

RECIPES = Path(__file__).resolve().parents[1] / "docs" / "recipes"


def has(*modules) -> bool:
    return all(importlib.util.find_spec(m) is not None for m in modules)


def needs(*modules):
    missing = [m for m in modules if importlib.util.find_spec(m) is None]
    return pytest.mark.skipif(bool(missing), reason=f"{', '.join(missing)} not installed; see docs/recipes/README.md")


def blocks(name: str, runnable: bool = True) -> list[tuple[str, str, int]]:
    return docblocks.blocks(RECIPES / name, runnable)


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    work = tmp_path_factory.mktemp("recipes")
    made = build(work / "built")
    assert made["codes"] == {"S1": 0, "S2": 0, "C1": 0}
    return made


@pytest.fixture
def workdir(built, tmp_path, monkeypatch):
    shutil.copytree(built["project"], tmp_path / "project")
    shutil.copy(built["spots"], tmp_path / "spots.csv")
    shutil.copy(built["cells"], tmp_path / "cells.csv")
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "tissuetie").write_text(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" -m tissuetie.cli "$@"\n')
    (shim / "tissuetie").chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("MPLBACKEND", "Agg")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def run_recipe(name: str, namespace: dict | None = None, *, only=None) -> dict:
    namespace = {"__name__": "recipe"} if namespace is None else namespace
    for language, code, line in blocks(name):
        if only and language not in only:
            continue
        where = f"{name}:{line}"
        if language == "python":
            exec(compile(code, where, "exec"), namespace)
        elif language == "bash":
            bash = docblocks.git_bash()
            if bash is None:
                pytest.skip("the recipe's shell blocks need a POSIX shell and Git Bash is not installed on this Windows machine")
            done = subprocess.run([bash, "-e", "-c", code], capture_output=True, text=True)
            assert done.returncode == 0, f"{where}\n{done.stdout}\n{done.stderr}"
        elif language == "r":
            Path("block.R").write_text(code)
            done = subprocess.run(["Rscript", "block.R"], capture_output=True, text=True)
            assert done.returncode == 0, f"{where}\n{done.stdout}\n{done.stderr}"
    return namespace


def stored(project: Path, section: str, layer: str = "layer") -> dict:
    return json.loads((project / "sections" / section / layer / "transform.json").read_text())


def expected_pixels(project: Path, section: str, xy: np.ndarray) -> np.ndarray:
    pair = next(p for p in json.loads((project / "project.json").read_text())["pairs"] if p["section"] == section)
    m = np.asarray(stored(project, section)["matrix"], float)
    return (xy @ m[:, :2].T + m[:, 2]) / pair["he_um_per_px"]


def spots(workdir: Path) -> np.ndarray:
    return pd.read_csv(workdir / "spots.csv")[["x", "y"]].to_numpy()


def on_tissue(image: np.ndarray, xy: np.ndarray) -> float:
    from scipy import ndimage

    tissue = ndimage.uniform_filter(image.astype(float).mean(axis=2), 15) < 225
    ij = np.round(xy).astype(int)
    ok = (ij[:, 0] >= 0) & (ij[:, 0] < tissue.shape[1]) & (ij[:, 1] >= 0) & (ij[:, 1] < tissue.shape[0])
    hit = np.zeros(len(xy), bool)
    hit[ok] = tissue[ij[ok, 1], ij[ok, 0]]
    return float(hit.mean())


@needs("scanpy", "anndata", "tifffile")
def test_scanpy_puts_spots_on_the_tissue_and_drops_the_untiered_section(built, workdir):
    ns = run_recipe("scanpy.md")
    adata = ns["adata"]
    assert adata.n_obs == 175 and list(adata.uns["spatial"]) == ["S1"]
    assert set(adata.obs["tier"]) == {"tissue_verified"} and set(adata.obs["tissuetie_version"]) == {tissuetie.__version__}
    assert adata.obs["residual_um"].iloc[0] == stored(workdir / "project", "S1")["residual_um"]
    want = expected_pixels(workdir / "project", "S1", spots(workdir))
    assert np.allclose(adata.obsm["spatial"], want, atol=0.01)
    assert np.allclose(adata.obsm["spatial_layer"], spots(workdir))
    hires = adata.uns["spatial"]["S1"]["images"]["hires"]
    scale = adata.uns["spatial"]["S1"]["scalefactors"]["tissue_hires_scalef"]
    assert on_tissue(hires, adata.obsm["spatial"] * scale) >= 0.95
    truth = (spots(workdir) @ built["truth"][:2, :2].T + built["truth"][:2, 2]) / 0.5
    assert np.abs(adata.obsm["spatial"] - truth).max() < 2.0
    assert np.abs(adata.obsm["spatial_layer"] / 0.5 - truth).max() > 100.0
    assert (workdir / "figures" / "show_tiered.png").stat().st_size > 5000


@needs("scanpy", "squidpy", "anndata", "tifffile")
def test_squidpy_draws_and_extracts_features_per_spot(workdir):
    ns = run_recipe("scanpy.md")
    run_recipe("squidpy.md", ns)
    adata = ns["adata"]
    features = adata.obsm["img_features"]
    assert list(features.index) == list(adata.obs_names)
    assert (workdir / "figures" / "show_squidpy_tiered.png").is_file() or list((workdir / "figures").glob("*squidpy*"))
    hires = adata.uns["spatial"]["S1"]["images"]["hires"]
    scale = adata.uns["spatial"]["S1"]["scalefactors"]["tissue_hires_scalef"]
    radius = adata.uns["spatial"]["S1"]["scalefactors"]["spot_diameter_fullres"] * scale / 2
    yy, xx = np.mgrid[:hires.shape[0], :hires.shape[1]]
    for k in (0, 60, 120):
        cx, cy = adata.obsm["spatial"][k] * scale
        disc = (xx - cx) ** 2 + (yy - cy) ** 2 <= radius ** 2
        assert abs(hires[..., 0][disc].mean() - features["summary_ch-0_mean"].iloc[k]) < 3.0


@needs("spatialdata", "tifffile", "zarr", "dask")
def test_spatialdata_attaches_the_record_as_a_transformation(workdir):
    import tifffile
    from spatialdata import read_zarr
    from spatialdata.transformations import Scale, get_transformation

    ns = run_recipe("spatialdata.md")
    sdata = read_zarr(str(workdir / "export" / "S1_layer.zarr"))
    assert set(sdata.coordinate_systems) == {"layer_um", "tissue_um"}
    scale = get_transformation(sdata["he"], to_coordinate_system="tissue_um")
    assert isinstance(scale, Scale) and np.allclose(scale.to_affine_matrix(("x", "y"), ("x", "y")), np.diag([0.5, 0.5, 1.0]))
    levels = [sdata["he"][k]["image"] for k in sorted(sdata["he"].keys())]
    assert levels[0].shape == (3, 3000, 3600)
    pair = json.loads((workdir / "project" / "project.json").read_text())["pairs"][0]
    with tifffile.TiffFile(pair["tissue_image"]) as tif:
        crop = tif.series[0].levels[0].asarray()[1000:1010, 2000:2010]
    assert np.array_equal(np.asarray(levels[0][:, 1000:1010, 2000:2010]).transpose(1, 2, 0), crop)
    want = expected_pixels(workdir / "project", "S1", spots(workdir)) * 0.5
    assert np.allclose(ns["placed"][["x", "y"]].to_numpy(), want, atol=1e-3)
    assert np.allclose(ns["mine_placed"][["x", "y"]].to_numpy(), want, atol=1e-3)
    assert sdata.attrs["tissuetie"]["tier"] == "tissue_verified" and tissuetie.read_record("project", "S1")["tier"] == "tissue_verified"


@needs("spatialdata")
def test_spatialdata_export_refuses_a_pending_section(workdir):
    done = subprocess.run(["tissuetie", "export", "project", "--kind", "spatialdata", "--section", "S2", "--out", "export"],
                          capture_output=True, text=True)
    assert done.returncode == 2 and "not exported" in done.stderr and "pending" in done.stderr
    assert not (workdir / "export").exists() or not list((workdir / "export").glob("S2*"))


@needs("napari", "tifffile", "zarr")
def test_napari_affine_lands_on_the_aligned_pixels(workdir):
    ns = run_recipe("napari.md")
    viewer = ns["viewer"]
    world = ns["world"]
    want = expected_pixels(workdir / "project", "S1", spots(workdir))
    assert np.allclose(world, want[:, ::-1] - 0.5, atol=0.01)
    image = viewer.layers["H&E"]
    assert image.multiscale and len(image.data) == 4 and image.data[0].shape == (3000, 3600, 3)
    assert np.allclose(image.extent.world, [[0, 0], [2999, 3599]])


def test_qupath_transform_and_geojson_match_tissuetie_apply(workdir):
    run_recipe("qupath.md")
    groove = Path("S1_to_he_pixels.groovy").read_text()
    numbers = [float(v) for v in re.search(r"new AffineTransform\(([^)]*)\)", groove).group(1).split(",")]
    m00, m10, m01, m11, m02, m12 = numbers
    xy = spots(workdir)
    moved = np.column_stack([m00 * xy[:, 0] + m01 * xy[:, 1] + m02, m10 * xy[:, 0] + m11 * xy[:, 1] + m12])
    done = subprocess.run(["tissuetie", "apply", "project", "spots.csv", "--section", "S1", "--out", "aligned.csv"], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    aligned = pd.read_csv("aligned.csv")
    assert np.allclose(moved, aligned[["tissue_x_px", "tissue_y_px"]].to_numpy(), atol=1e-6)
    assert "tier tissue_verified" in groove and "PathObjectTools.transformObject" in groove
    collection = json.loads(Path("export/S1_layer.geojson").read_text())
    assert collection["type"] == "FeatureCollection" and len(collection["features"]) == 175
    assert {f["geometry"]["type"] for f in collection["features"]} == {"Point"}
    pts = np.array([f["geometry"]["coordinates"] for f in collection["features"]])
    assert np.allclose(pts, aligned[["tissue_x_px", "tissue_y_px"]].to_numpy(), atol=1e-3)
    assert collection["tissuetie"]["tier"] == "tissue_verified" and "pixel-edge" in collection["tissuetie"]["coordinate_convention"]
    assert {f["properties"]["window_state"] for f in collection["features"]} <= {"measured", "inconclusive", "not_measurable", "outside", "not_listed"}


def test_qupath_groovy_follows_the_layer_pixel_size(workdir):
    code = "\n".join(c for lang, c, _ in blocks("qupath.md") if lang == "python")
    assert 'LAYER_UM_PER_PX = pair.get("layer_um_per_px") or 1.0' in code
    exec(compile(code.replace('LAYER_UM_PER_PX = pair.get("layer_um_per_px") or 1.0', "LAYER_UM_PER_PX = 2.0"), "qupath.md:scaled", "exec"),
         {"__name__": "recipe"})
    groove = Path("S1_to_he_pixels.groovy").read_text()
    m00, m10, m01, m11, m02, m12 = [float(v) for v in re.search(r"new AffineTransform\(([^)]*)\)", groove).group(1).split(",")]
    xy = spots(workdir)
    want = expected_pixels(workdir / "project", "S1", xy * 2.0)
    moved = np.column_stack([m00 * xy[:, 0] + m01 * xy[:, 1] + m02, m10 * xy[:, 0] + m11 * xy[:, 1] + m12])
    assert np.allclose(moved, want, atol=1e-6)


def test_explorer_matrix_is_the_documented_direction_and_pending_is_refused(workdir):
    run_recipe("xenium_explorer.md")
    doc = stored(workdir / "project", "C1")
    pair = next(p for p in json.loads((workdir / "project" / "project.json").read_text())["pairs"] if p["section"] == "C1")
    m = np.vstack([doc["matrix"], [0, 0, 1]])
    want = np.diag([1 / 0.2125, 1 / 0.2125, 1.0]) @ np.linalg.inv(m) @ np.diag([pair["he_um_per_px"]] * 2 + [1.0])
    assert np.allclose(np.loadtxt("explorer/C1_imagealignment.csv", delimiter=","), want, atol=1e-9)
    refused = subprocess.run(["tissuetie", "export", "project", "--kind", "explorer_csv", "--section", "S2",
                              "--fixed-um-per-px", "0.2125", "--out", "refused"], capture_output=True, text=True)
    assert refused.returncode != 0 and "pending" in refused.stderr
    assert not list(Path("refused").glob("*.csv"))


@pytest.mark.skipif(shutil.which("Rscript") is None, reason="Rscript not installed; docs/recipes/r.md is then untested")
def test_seurat_recipe(workdir):
    probe = subprocess.run(["Rscript", "-e", "quit(status = !all(sapply(c('Seurat', 'png', 'jsonlite'), requireNamespace, quietly = TRUE)))"])
    if probe.returncode:
        pytest.skip("Seurat, png or jsonlite is not installed in R; docs/recipes/r.md is then untested")
    run_recipe("r.md")
    got = pd.read_csv("seurat_coordinates.csv", index_col=0)
    want = expected_pixels(workdir / "project", "S1", spots(workdir))
    assert len(got) == 175 and np.allclose(got["x"], want[:, 1], atol=0.01) and np.allclose(got["y"], want[:, 0], atol=0.01)
    assert Path("seurat_spatial.png").stat().st_size > 5000


def test_untested_blocks_are_named_as_untested():
    r = (RECIPES / "r.md").read_text()
    assert "untested" in r.split("## You need")[0] and len([b for b in blocks("r.md", runnable=False) if "untested" in b[1] or b[0] == "r"]) >= 3
    assert "Untested" in (RECIPES / "batch.md").read_text()


@needs("tifffile", "zarr", "PIL")
def test_tiles_are_cut_at_the_aligned_positions_and_skip_the_untiered_section(workdir):
    import tifffile

    ns = run_recipe("tiles.md")
    manifest = pd.read_csv("tiles/manifest.csv")
    assert set(manifest["section"]) == {"S1", "C1"} and (manifest["tier"] == "tissue_verified").all()
    assert any(s[0] == "S2" and s[1] == "no tier" for s in ns["skipped"])
    assert (manifest["section"] == "S1").sum() <= 175 and (manifest["section"] == "C1").sum() == 200
    assert (manifest["tile_px"] == 224).all() and np.allclose(manifest["tile_um"], 112.0)
    pair = json.loads((workdir / "project" / "project.json").read_text())["pairs"][0]
    with tifffile.TiffFile(pair["tissue_image"]) as tif:
        slide = tif.series[0].levels[0].asarray()
    from PIL import Image

    for _, r in manifest.sample(5, random_state=0).iterrows():
        tile = np.asarray(Image.open(r["tile"]))
        left, top = int(round(r["x_px"] - 112)), int(round(r["y_px"] - 112))
        assert np.array_equal(tile, slide[top:top + 224, left:left + 224])
    cells = pd.read_csv("cells.csv").iloc[:200]
    first = manifest[manifest["section"] == "C1"].iloc[0]
    want = expected_pixels(workdir / "project", "C1", cells[["x", "y"]].to_numpy())[0]
    assert first["id"] == cells["id"].iloc[0] and np.allclose([first["x_px"], first["y_px"]], want, atol=0.01)


@needs("tifffile", "zarr", "PIL")
def test_tiles_leave_out_points_in_unread_windows(workdir):
    path = workdir / "project" / "sections" / "S1" / "layer" / "measurement.json"
    doc = json.loads(path.read_text())
    windows = doc["measurement"]["window_map"]
    for w in windows[:5]:
        w["state"], w["offset_um"], w["length_um"] = "inconclusive", None, None
    path.write_text(json.dumps(doc))
    run_recipe("tiles.md")
    manifest = pd.read_csv("tiles/manifest.csv")
    aligned = pd.read_csv("S1_aligned.csv").set_index("id")
    kept = aligned.loc[manifest[manifest["section"] == "S1"]["id"]]
    unread = {(w["x"], w["y"]) for w in windows[:5]}
    cell = list(zip(np.floor(kept["tissue_x_um"] / 160).astype(int), np.floor(kept["tissue_y_um"] / 160).astype(int)))
    assert not unread & set(cell)
    all_cells = list(zip(np.floor(aligned["tissue_x_um"] / 160).astype(int), np.floor(aligned["tissue_y_um"] / 160).astype(int)))
    assert any(c in unread for c in all_cells)


@pytest.fixture
def batch_dir(built, tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    cells = pd.read_csv(built["cells"])
    for name, part in (("A", cells.iloc[::2]), ("B", cells.iloc[1::2])):
        part[["x", "y"]].to_csv(data / f"{name}.csv", index=False)
        os.symlink(built["image"], data / f"{name}.ome.tiff")
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "tissuetie").write_text(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" -m tissuetie.cli "$@"\n')
    (shim / "tissuetie").chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def check_summary(path: Path):
    table = pd.read_csv(path, sep="\t")
    assert sorted(table["section"]) == ["A", "B"] and set(table["tier"]) <= {"tissue_verified", "nucleus_verified", "pending"}
    assert table["tier"].ne("pending").all()
    assert list(table.columns)[:3] == ["project", "section", "layer"]


def test_batch_shell_loop(batch_dir):
    run_recipe("batch.md", only={"bash"})
    check_summary(batch_dir / "project" / "summary.tsv")
    assert not (batch_dir / "failed.txt").exists()
    assert sorted(p["section"] for p in json.loads((batch_dir / "project" / "project.json").read_text())["pairs"]) == ["A", "B"]


@pytest.mark.skipif(not has("snakemake"), reason="snakemake not installed; see docs/recipes/README.md")
def test_batch_snakemake(batch_dir):
    code = next(c for lang, c, _ in blocks("batch.md") if lang == "snakemake")
    Path("Snakefile").write_text(code)
    done = subprocess.run([sys.executable, "-m", "snakemake", "-c", "2", "--quiet"], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    check_summary(batch_dir / "project" / "summary.tsv")


def test_nextflow_file_is_balanced_and_runs_the_same_command():
    code = next(c for lang, c, _ in blocks("batch.md", runnable=False) if lang == "nextflow")
    assert code.count("{") == code.count("}") and code.count("(") == code.count(")") and code.count('"""') == 2
    shell = next(c for lang, c, _ in blocks("batch.md") if lang == "bash")
    for flag in ("--unit cells", "--pairing same_section", "--section", "--out"):
        assert flag in code and flag in shell


def test_every_recipe_states_its_convention_and_the_tier_rule():
    names = [p.name for p in sorted(RECIPES.glob("*.md")) if p.name != "README.md"]
    assert len(names) == 9
    banned = re.compile(r"\b(simply|just|v1|v2|legacy)\b", re.I)
    index = (RECIPES / "README.md").read_text()
    for name in names:
        text = (RECIPES / name).read_text()
        head = " ".join(text.split("##")[0].split())
        assert "Convention:" in head and "is not joined to its image" in head, name
        assert not banned.search(text), name
        assert name in index, name
