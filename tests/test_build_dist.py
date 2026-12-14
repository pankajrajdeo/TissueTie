import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_dist", ROOT / "tools" / "build_dist.py")
build_dist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_dist)

SAMPLE = """# TissueTie

[![tests](https://github.com/pankajrajdeo/TissueTie/actions/workflows/tests.yml/badge.svg)](https://github.com/pankajrajdeo/TissueTie/actions/workflows/tests.yml)
[![licence](https://img.shields.io/badge/licence-BSD--3--Clause-blue.svg)](LICENSE)
[![local badge](docs/figures/badge.svg)](./docs/INSTALL.md#extras)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/overview-dark.png">
  <img src="docs/figures/overview-light.png" width="880" alt="a flow">
</picture>

See [the tiers](docs/TIERS.md), [the site](https://example.org/a/b), [this section](#install) and [mail](mailto:a@b.org).

![the overlay](docs/figures/overlay.png "an overlay")

<a href="CONTRIBUTING.md">contributing</a> and <a href='https://example.org/'>site</a>

```
[not a link](docs/NOPE.md)
```

Use `[x](docs/INLINE.md)` as written.
"""

BLOB = "https://github.com/pankajrajdeo/TissueTie/blob/v0.1.1/"
RAW = "https://raw.githubusercontent.com/pankajrajdeo/TissueTie/v0.1.1/"


def test_the_packaged_readme_has_every_relative_link_and_image_pinned_to_the_tag():
    out, count = build_dist.absolute_readme(SAMPLE, "0.1.1")
    assert f"](LICENSE)" not in out
    assert f"[![licence](https://img.shields.io/badge/licence-BSD--3--Clause-blue.svg)]({BLOB}LICENSE)" in out
    assert f"[![local badge]({RAW}docs/figures/badge.svg)]({BLOB}docs/INSTALL.md#extras)" in out
    assert f'srcset="{RAW}docs/figures/overview-dark.png"' in out
    assert f'<img src="{RAW}docs/figures/overview-light.png" width="880"' in out
    assert f"[the tiers]({BLOB}docs/TIERS.md)" in out
    assert f"![the overlay]({RAW}docs/figures/overlay.png \"an overlay\")" in out
    assert f'<a href="{BLOB}CONTRIBUTING.md">' in out
    assert count == 8


def test_absolute_urls_anchors_mail_links_code_and_the_input_are_left_alone():
    out, _ = build_dist.absolute_readme(SAMPLE, "0.1.1")
    assert "[the site](https://example.org/a/b)" in out
    assert "[this section](#install)" in out and "[mail](mailto:a@b.org)" in out
    assert "<a href='https://example.org/'>" in out
    assert "[not a link](docs/NOPE.md)" in out and "`[x](docs/INLINE.md)`" in out
    assert "(https://github.com/pankajrajdeo/TissueTie/actions/workflows/tests.yml/badge.svg)](https://github.com/pankajrajdeo/TissueTie/actions/workflows/tests.yml)" in out
    again, count = build_dist.absolute_readme(out, "0.1.1")
    assert again == out and count == 0


def test_a_tag_build_must_name_the_version_of_the_source():
    assert build_dist.tag_problem("0.1.1", "tag", "v0.1.1") is None
    assert build_dist.tag_problem("0.1.1", "branch", "main") is None
    assert build_dist.tag_problem("0.1.1", "", "") is None
    assert "v0.1.1" in build_dist.tag_problem("0.1.1", "tag", "v0.1.0")
    assert "v0.1.1" in build_dist.tag_problem("0.1.1", "tag", "0.1.1")


def test_a_wheel_without_the_review_app_is_refused():
    good = ["tissuetie/__init__.py", "tissuetie/serve/static/index.html", "tissuetie/serve/static/assets/index-ab12.js"]
    assert build_dist.wheel_problems(good) == []
    assert any("index.html" in p for p in build_dist.wheel_problems(good[:1] + good[2:]))
    assert any("assets" in p for p in build_dist.wheel_problems(good[:2]))


def test_an_sdist_with_benchmark_data_or_a_large_file_is_refused():
    ok = [("tissuetie-0.1.1/src/tissuetie/__init__.py", 100), ("tissuetie-0.1.1/PKG-INFO", 2000)]
    assert build_dist.sdist_problems(ok) == []
    for folder in ("results", "benchmarks", "local_data", "web/node_modules"):
        bad = build_dist.sdist_problems(ok + [(f"tissuetie-0.1.1/{folder}/a.tsv", 10)])
        assert len(bad) == 1 and folder in bad[0]
    big = build_dist.sdist_problems(ok + [("tissuetie-0.1.1/src/tissuetie/big.bin", 5_000_001)])
    assert len(big) == 1 and "big.bin" in big[0]


def test_the_verdict_is_the_last_line_of_align_output_and_a_tier_in_it():
    out = "cells/layer: nucleus_verified, 0.0 um on tissue the fit did not see, verified\n"
    assert build_dist.verdict_line(out) == out.strip()
    assert build_dist.verdict_line("a: pending, no\nNext: do this\n") is None
    assert build_dist.verdict_line("") is None
