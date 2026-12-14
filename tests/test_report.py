import base64
import io
import json
import re
from pathlib import Path

import pytest

from tissuetie import demo, report
from tissuetie.cli import main
from tissuetie.project import pair_files

WRONG = "1,0,-100,0,1,-100"


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    root = tmp_path_factory.mktemp("report")
    folder = root / "demo"
    demo.write_demo(folder)
    project = folder / "project"
    cells_report = root / "cells.html"
    args = ["--image", str(folder / demo.SLIDE), "--out", str(project)]
    assert main(["align", str(folder / demo.CELLS), *args, "--section", "cells", "--report", str(cells_report)]) == 0
    assert main(["align", str(folder / demo.SPOTS), *args, "--section", "spots"]) == 0
    wrong_report = root / "wrong.html"
    assert main(["check", WRONG, "--molecular", str(folder / demo.CELLS), "--image", str(folder / demo.SLIDE),
                 "--report", str(wrong_report)]) == 1
    return {"root": root, "folder": folder, "project": project, "cells": cells_report, "wrong": wrong_report}


def record(project: Path, section: str):
    folder = project / "sections" / section / "layer"
    transform, measurement = pair_files(folder)
    return json.loads(transform.read_text(encoding="utf-8")), json.loads(measurement.read_text(encoding="utf-8"))


def fields(text: str) -> dict:
    return {k: json.loads(v.replace("&quot;", '"')) for k, v in re.findall(r'data-field="(\w+)" data-value="([^"]*)"', text)}


def test_a_report_is_written_only_when_it_is_asked_for(made):
    assert made["cells"].is_file() and made["wrong"].is_file()
    assert not list(made["project"].rglob("*.html")) and not list(made["folder"].glob("*.html"))


def test_the_numbers_in_the_report_are_the_ones_the_record_holds(made):
    doc, measurement = record(made["project"], "cells")
    block = measurement["measurement"]
    got = fields(made["cells"].read_text(encoding="utf-8"))
    assert got["residual_um"] == doc["residual_um"]
    assert got["covered_share"] == block["covered_share"] and got["largest_unread_share"] == block["largest_unread_share"]
    assert len(re.findall(r"<rect class=k", made["cells"].read_text(encoding="utf-8"))) == len(block["window_map"])


def test_the_report_of_a_check_holds_the_numbers_of_its_measurement(made):
    text = made["wrong"].read_text(encoding="utf-8")
    got = fields(text)
    assert got["residual_um"] == pytest.approx(408.71, abs=0.01) and got["covered_share"] == 0.0 and got["largest_unread_share"] == 1.0
    assert "six numbers given" in text and "No overlay picture is stored" in text and "Next:" in text


def test_the_report_names_no_network_resource(made):
    for path in (made["cells"], made["wrong"]):
        text = path.read_text(encoding="utf-8")
        assert "http://" not in text and "https://" not in text
        assert not re.search(r"<link\b|@import|<script[^>]+src=|<img[^>]+src=\"(?!data:)|url\((?!#)", text)


def test_each_tier_renders_its_chip_with_its_shape(made):
    cells = report.project_views(made["project"], [("cells", "layer")])
    spots = report.project_views(made["project"], [("spots", "layer")])
    assert cells[0]["tier"] == "nucleus_verified" and spots[0]["tier"] == "tissue_verified"
    page = report.render(cells + spots, "t")
    assert "Nucleus-verified" in page and "Tissue-verified" in page and '<circle cx="7"' in page and '<rect x="1.5" y="1.5"' in page
    pending = made["wrong"].read_text(encoding="utf-8")
    assert "Pending" in pending and '<path d="M7 1.5 13 12.5H1Z"/>' in pending and 'data-tier="pending"' in pending


def test_the_window_legend_is_outside_the_map_and_the_map_is_one_tab_stop(made):
    text = made["cells"].read_text(encoding="utf-8")
    legend, box = text.index('<ul class="legend"'), text.index('<div class="mapbox"')
    assert legend < box
    svg = text[text.index("<svg class=map", box):text.index("</svg>", box)]
    assert "legend" not in svg and "<title>" not in svg and "tabindex" not in svg.replace("<svg class=map tabindex=-1", "")
    assert svg.count("<rect class=k") == len(json.loads(re.search(r'<script type="application/json">(.*?)</script>', text).group(1))["w"])


def test_a_section_of_about_4000_windows_costs_under_100_bytes_a_window_and_the_overlay_is_cut_to_1600_pixels(tmp_path):
    from PIL import Image

    import numpy as np

    from report_synthetic import section_windows, synthetic_view

    windows = section_windows()
    assert 3800 <= len(windows) <= 4600
    plain = report.render([synthetic_view(windows)], "t")
    empty = report.render([{**synthetic_view(windows), "measurement": {**synthetic_view(windows)["measurement"], "window_map": []}}], "t")
    assert (len(plain) - len(empty)) / len(windows) < 100
    assert plain.count("<title>") == 1 and plain.count("<rect class=k") == len(windows)
    rng = np.random.default_rng(0)
    big = tmp_path / "overlay.jpg"
    Image.fromarray((rng.random((2000, 2400, 3)) * 255).astype("uint8")).save(big, quality=90)
    page = report.render([synthetic_view(windows, big)], "t")
    sent = base64.b64decode(re.search(r"data:image/jpeg;base64,([^\"]+)", page).group(1))
    assert max(Image.open(io.BytesIO(sent)).size) == 1600 and "reduced from 2400 by 2000 to 1600 by 1333" in page
    assert "sections/cervix/layer/overlay.jpg in the project folder" in page and big.stat().st_size > len(sent)


def test_a_long_unbroken_path_may_wrap_anywhere_and_the_map_box_scrolls_by_itself():
    from report_synthetic import synthetic_view

    page = report.render([synthetic_view()], "t")
    css = page[page.index("<style>"):page.index("</style>")]
    assert "td,li,p,.verdict,.mono,.sha{overflow-wrap:anywhere}" in css and "main,.block,.winmap{min-width:0;max-width:100%}" in css
    assert "td.pass,td.v{overflow-wrap:normal}" in css
    assert re.search(r"\.mapbox\{overflow:auto;[^}]*max-width:100%", css)


def test_the_report_embeds_the_overlay_written_by_align_and_says_so_when_there_is_none(made, tmp_path):
    assert "data:image/jpeg;base64," in made["cells"].read_text(encoding="utf-8")
    views = report.project_views(made["project"], [("cells", "layer")])
    views[0]["overlay"] = tmp_path / "gone.jpg"
    assert "No overlay picture is stored" in report.render(views, "t")


def test_a_window_is_coloured_by_its_length_against_the_limits_of_its_own_route():
    both = {"nucleus_level": 3.0, "tissue_level": 28.0}
    measured = lambda n: {"state": "measured", "length_um": n}
    assert [report.window_state(measured(n), both) for n in (2.9, 3.0, 3.1, 28.0, 28.1)] == ["nucleus", "nucleus", "tissue", "tissue", "beyond"]
    assert report.window_state(measured(0.2), {"tissue_level": 28.0}) == "tissue"
    assert report.window_state({"state": "inconclusive", "length_um": None}, both) == "inconclusive"
    assert report.window_state({"state": "not_measurable", "length_um": None}, both) == "unmeasurable"


def test_export_report_writes_one_page_with_one_block_for_each_section_of_a_project_and_leaves_none_out(made, capsys):
    assert main(["export", str(made["project"]), "--kind", "report"]) == 0
    path = Path(capsys.readouterr().out.strip())
    assert path == made["project"] / "exports" / "report.html"
    text = path.read_text(encoding="utf-8")
    assert text.count('<section class="block"') == 2 and 'data-section="cells"' in text and 'data-section="spots"' in text
    assert main(["export", str(made["project"]), "--kind", "report", "--section", "spots", "--out", str(made["root"] / "one")]) == 0
    assert (made["root"] / "one" / "report.html").read_text(encoding="utf-8").count('<section class="block"') == 1


def test_the_settings_that_differ_from_the_defaults_are_listed_and_nothing_else(made):
    out = made["root"] / "settings.html"
    assert main(["check", "1,0,-900,0,1,-600", "--molecular", str(made["folder"] / demo.CELLS), "--image", str(made["folder"] / demo.SLIDE),
                 "--um-per-px", "0.5", "--set", "limits.nucleus_um=5", "--report", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "--um-per-px 0.5" in text and "nucleus_residual_um = 5 (default 3)" in text and "tissue_residual_um" not in text
    assert "None: every setting is the default." in made["cells"].read_text(encoding="utf-8")
