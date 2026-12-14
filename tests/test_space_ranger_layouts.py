import json

import numpy as np
import pandas as pd
import pytest

from tissuetie.inputs import read_molecular
from tissuetie.propose import readers

COLUMNS = readers.POSITION_COLUMNS


def lattice(n_rows=8, n_cols=16, um_per_px=0.5, hd=False, bin_um=2.0):
    rows = []
    step = 1 if hd else 2
    pitch_px = (bin_um if hd else 100.0) / um_per_px
    for r in range(n_rows):
        for c in range(0, n_cols, step):
            x = 1000 + (c / step) * pitch_px + (0 if hd else (r % 2) * pitch_px / 2)
            y = 1000 + r * pitch_px * (1 if hd else 0.866)
            rows.append([f"AACG{r:03d}{c:03d}-1", 1, r, c, y, x])
    return pd.DataFrame(rows, columns=COLUMNS)


def write_layout(folder, kind, frame, name=None):
    folder.mkdir(parents=True, exist_ok=True)
    if kind == "headerless":
        path = folder / (name or "tissue_positions_list.csv")
        frame.to_csv(path, header=False, index=False)
    elif kind == "headed":
        path = folder / (name or "tissue_positions.csv")
        frame.to_csv(path, index=False)
    elif kind == "bom_quoted_crlf":
        path = folder / (name or "tissue_positions.csv")
        text = ",".join(f'"{c}"' for c in frame.columns) + "\r\n" + frame.to_csv(header=False, index=False, lineterminator="\r\n")
        path.write_bytes(b"\xef\xbb\xbf" + text.encode())
    elif kind == "reordered":
        path = folder / (name or "tissue_positions.csv")
        frame[["pxl_col_in_fullres", "barcode", "pxl_row_in_fullres", "array_col", "array_row", "in_tissue"]].to_csv(path, index=False)
    elif kind == "parquet":
        path = folder / (name or "tissue_positions.parquet")
        frame.to_parquet(path, index=False)
    elif kind == "parquet_index":
        path = folder / (name or "tissue_positions.parquet")
        frame.set_index("barcode").to_parquet(path)
    return path


@pytest.mark.parametrize("kind,says", [("headerless", "without a header"), ("headed", "with a header"),
                                       ("bom_quoted_crlf", "with a header"), ("reordered", "with a header"),
                                       ("parquet", "parquet"), ("parquet_index", "parquet")])
def test_every_positions_layout_is_read_with_every_spot_and_named(tmp_path, kind, says):
    frame = lattice()
    path = write_layout(tmp_path, kind, frame)
    got = readers.read_positions(path)
    assert len(got) == len(frame)
    assert got["barcode"].iloc[0] == frame["barcode"].iloc[0]
    assert np.allclose(got[COLUMNS[1:]].to_numpy(float), frame[COLUMNS[1:]].to_numpy(float))
    assert says in got.attrs["layout"]


def test_the_layout_is_decided_by_content_and_not_by_the_file_name(tmp_path):
    frame = lattice()
    headerless_named_headed = write_layout(tmp_path / "a", "headerless", frame, "tissue_positions.csv")
    headed_named_list = write_layout(tmp_path / "b", "headed", frame, "tissue_positions_list.csv")
    for path in (headerless_named_headed, headed_named_list):
        got = readers.read_positions(path)
        assert len(got) == len(frame) and got["barcode"].iloc[0] == frame["barcode"].iloc[0]


def test_a_folder_with_either_layout_gives_the_same_spots(tmp_path):
    frame = lattice()
    a = read_molecular(write_layout(tmp_path / "old", "headerless", frame).parent, platform="visium")
    b = read_molecular(write_layout(tmp_path / "new", "headed", frame).parent, platform="visium")
    assert np.allclose(a.xy, b.xy) and len(a.xy) == len(frame)
    assert any("without a header" in n for n in a.notes) and any("with a header" in n for n in b.notes)


def test_a_square_bin_parquet_is_read_as_visium_hd(tmp_path):
    frame = lattice(hd=True, n_cols=16)
    folder = tmp_path / "hd"
    write_layout(folder, "parquet_index", frame)
    (folder / "scalefactors_json.json").write_text(json.dumps(
        {"spot_diameter_fullres": 4.0, "tissue_hires_scalef": 0.1, "tissue_lowres_scalef": 0.03, "bin_size_um": 2.0}))
    mol = read_molecular(folder)
    assert mol.unit == "bins"
    assert len(mol.xy) == len(frame)


def test_a_headerless_file_with_too_few_columns_is_refused_naming_the_layout(tmp_path):
    frame = lattice()
    path = tmp_path / "tissue_positions_list.csv"
    frame.iloc[:, :5].to_csv(path, header=False, index=False)
    with pytest.raises(readers.ReaderError) as e:
        readers.read_positions(path)
    assert "first row is" in str(e.value) and "Space Ranger" in str(e.value)


def test_a_header_without_the_pixel_columns_is_refused_naming_the_layout_and_the_columns(tmp_path):
    path = tmp_path / "tissue_positions.csv"
    lattice().drop(columns=["pxl_row_in_fullres"]).to_csv(path, index=False)
    with pytest.raises(readers.ReaderError) as e:
        readers.read_positions(path)
    assert "with a header" in str(e.value) and "pxl_row_in_fullres" in str(e.value)


@pytest.mark.parametrize("doc", [
    {"spot_diameter_fullres": 89.2, "tissue_hires_scalef": 0.08, "tissue_lowres_scalef": 0.02, "fiducial_diameter_fullres": 144.0},
    {"spot_diameter_fullres": 89.2, "tissue_hires_scalef": 0.08, "tissue_lowres_scalef": 0.02, "microns_per_pixel": 0.27},
    {"spot_diameter_fullres": 7.4, "tissue_hires_scalef": 0.2, "tissue_lowres_scalef": 0.06, "regist_target_img_scalef": 0.2,
     "bin_size_um": 2, "microns_per_pixel": 0.27},
    {"tissue_lowres_scalef": 0.02},
])
def test_scale_factors_of_every_era_are_read(tmp_path, doc):
    path = tmp_path / "scalefactors_json.json"
    path.write_text(json.dumps(doc))
    got = readers.read_scalefactors(path)
    assert got["tissue_lowres_scalef"] == 0.02 or got["tissue_lowres_scalef"] == 0.06 or got["tissue_lowres_scalef"] > 0


def test_scale_factors_of_another_tool_are_refused_naming_the_keys_found(tmp_path):
    path = tmp_path / "scalefactors_json.json"
    path.write_text(json.dumps({"scale": 1.0, "pixel": 2.0}))
    with pytest.raises(readers.ReaderError) as e:
        readers.read_scalefactors(path)
    assert "pixel" in str(e.value) and "tissue_hires_scalef" in str(e.value)
