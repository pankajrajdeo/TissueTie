import numpy as np
import pandas as pd
import pytest
import tifffile

from tissuetie.propose import nucleus_layer, reference_reader, supplied as sup

OME = ('<?xml version="1.0"?><OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06"><Image ID="Image:0">'
       '<Pixels ID="Pixels:0" DimensionOrder="XYZCT" Type="uint16" SizeX="300" SizeY="200" SizeZ="1" SizeC="{n}" SizeT="1">'
       '{channels}</Pixels></Image><StructuredAnnotations>{purposes}</StructuredAnnotations></OME>')


def _channel_stack(path, names, purposes, nuclear, seed=0):
    rng = np.random.default_rng(seed)
    stack = np.zeros((len(names), 200, 300), np.uint16)
    stack[nuclear] = (rng.random((200, 300)) ** 6 * 30000).astype(np.uint16)
    channels = "".join(f'<Channel ID="Channel:{i}" Name="{n}" SamplesPerPixel="1"/>' for i, n in enumerate(names))
    notes = "".join(f'<MapAnnotation ID="Annotation:{i}"><Value><M K="Purpose">{p}</M></Value></MapAnnotation>' for i, p in enumerate(purposes))
    tifffile.imwrite(path, stack, photometric="minisblack", metadata={"axes": "CYX"}, description=OME.format(n=len(names), channels=channels, purposes=notes))
    return stack


@pytest.mark.parametrize("n", [3, 4])
def test_a_channel_stack_is_not_read_as_colour_and_gives_its_nuclear_channel(tmp_path, n):
    names = ["DAPI", "Boundary", "18S", "Vimentin"][:n]
    _channel_stack(tmp_path / "morphology.ome.tif", names, ["Nuclear", "Boundary", "RNA", "Protein"][:n], 0)
    image, reduction = reference_reader.read(tmp_path / "morphology.ome.tif")
    assert image.ndim == 2 and image.shape == (200, 300) and reduction == 1.0
    assert image.dtype == np.uint8 and image.std() > 10 and (image < 255).mean() > 0.5


def test_the_nuclear_channel_is_found_by_its_annotation_then_by_name_then_is_the_first(tmp_path):
    names = ["Cy5", "Nuclei stain", "FITC", "TRITC"]
    _channel_stack(tmp_path / "a.ome.tif", names, ["Boundary", "Nuclear", "RNA", "Protein"], 1, seed=1)
    with tifffile.TiffFile(tmp_path / "a.ome.tif") as tif:
        xml = tif.ome_metadata
    assert reference_reader.nuclear_channel(xml, 4) == 1
    assert reference_reader.nuclear_channel(xml.replace("Nuclear", "Boundary"), 4) == 1
    assert reference_reader.nuclear_channel(xml.replace("Nuclear", "Boundary").replace("Nuclei", "Stain"), 4) == 0
    image, _ = reference_reader.read(tmp_path / "a.ome.tif")
    assert image.std() > 10


def test_an_interleaved_colour_tiff_is_still_read_as_colour(tmp_path):
    rgb = (np.random.default_rng(2).random((120, 160, 3)) * 255).astype(np.uint8)
    tifffile.imwrite(tmp_path / "c.tif", rgb, photometric="rgb")
    image, reduction = reference_reader.read(tmp_path / "c.tif")
    assert image.shape == (120, 160, 3) and reduction == 1.0 and np.array_equal(image, rgb)


def test_nucleus_centroids_are_read_from_the_polygon_file_beside_the_cell_table(tmp_path):
    rng = np.random.default_rng(3)
    centres = rng.random((400, 2)) * 500
    angles = np.linspace(0, 2 * np.pi, 12, endpoint=False)
    rows = [(f"c{i}", x + 3 * np.cos(a), y + 3 * np.sin(a)) for i, (x, y) in enumerate(centres) for a in angles]
    pd.DataFrame(rows, columns=["cell_id", "vertex_x", "vertex_y"]).to_parquet(tmp_path / "nucleus_boundaries.parquet")
    cells = tmp_path / "cells.parquet"
    pd.DataFrame({"x_centroid": centres[:, 0], "y_centroid": centres[:, 1]}).to_parquet(cells)
    found, name = nucleus_layer.read_beside([cells, None], 400)
    assert name == "nucleus_boundaries.parquet" and found.shape == (400, 2)
    order = np.lexsort((found[:, 1], found[:, 0]))
    expected = centres[np.lexsort((centres[:, 1], centres[:, 0]))]
    assert np.abs(found[order] - expected).max() < 1e-6
    assert nucleus_layer.read_beside([cells], 5000) == (None, None)
    assert nucleus_layer.read_beside([tmp_path / "sub" / "cells.parquet"], 400) == (None, None)


def test_a_stack_with_missing_channel_files_gives_one_note_naming_the_channel_used(tmp_path, caplog):
    import logging

    import tifffile

    from tissuetie.propose import reference_reader

    stack = np.random.default_rng(0).integers(0, 4000, (3, 64, 64), dtype=np.uint16)
    path = tmp_path / "stack.ome.tif"
    tifffile.imwrite(path, stack, photometric="minisblack", metadata={"axes": "CYX", "Channel": {"Name": ["Other", "DAPI", "Third"]}})
    logging.getLogger("tifffile").warning("OME series missing file 'x.ome.tif'")
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="tifffile"):
        reference_reader.read(path)
    assert reference_reader.LAST_NOTE and "channel 1 (DAPI)" in reference_reader.LAST_NOTE
    assert not [r for r in caplog.records if r.name == "tifffile"]


def test_only_the_nuclear_channel_of_a_stack_is_decoded(tmp_path, monkeypatch):
    names = ["Cy5", "Nuclei stain", "FITC", "TRITC"]
    stack = _channel_stack(tmp_path / "a.ome.tif", names, ["Boundary", "Nuclear", "RNA", "Protein"], 1, seed=1)
    decoded = []
    real = tifffile.TiffPage.asarray

    def spy(self, *a, **k):
        decoded.append(self.index)
        return real(self, *a, **k)

    def whole_stack(self, *a, **k):
        raise AssertionError("the whole channel stack was read")

    monkeypatch.setattr(tifffile.TiffPage, "asarray", spy)
    monkeypatch.setattr(tifffile.TiffPageSeries, "asarray", whole_stack)
    image, _ = reference_reader.read(tmp_path / "a.ome.tif")
    assert decoded == [1] and image.shape == stack.shape[1:]
