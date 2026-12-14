import json

import numpy as np
import pytest
import tifffile

from tissuetie.propose import supplied as sup

SCALEFACTORS = {"spot_diameter_fullres": 29.2, "bin_size_um": 8.0, "microns_per_pixel": 0.27380817798463214,
                "tissue_hires_scalef": 0.084381066, "tissue_lowres_scalef": 0.008438107}


def _load(tmp_path, declared):
    sf = tmp_path / "scalefactors_json.json"
    sf.write_text(json.dumps(SCALEFACTORS))
    ref = tmp_path / "counts.tif"
    tifffile.imwrite(ref, (np.random.default_rng(0).random((64, 64)) * 255).astype(np.uint8))
    return sup.load(sup.Files(scalefactors=sf, reference_image=ref, reference_um_per_px=declared), he_um_per_px=0.2738)


def notes(out):
    return [n for n in out.notes if n.startswith(sup.PIXEL_NOTE) and "scale factors give" in n]


@pytest.mark.parametrize("declared,expected", [(4.0, 0), (3.2449, 0), (3.3, 1), (3.0, 1), (0.5, 0)])
def test_a_reference_image_of_another_pixel_size_is_not_compared_with_the_hires_image(tmp_path, declared, expected):
    assert len(notes(_load(tmp_path, declared))) == expected
