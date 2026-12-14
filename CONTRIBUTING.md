# Contributing

## Set up

Python 3.11 to 3.13. From a checkout:

```
python -m venv .venv && . .venv/bin/activate
pip install -e ".[app,test]"
```

`pip install -e ".[all,test]"` adds the optional readers and the non-rigid refinement (about 0.9 GB for the ITK libraries).
The review app in `web/` needs Node 18 or newer and pnpm only when you change it: `python tools/package_web.py --build`, then
`pnpm --dir web test` and `pnpm --dir web type-check` (the scripts are in `web/package.json`).

## Run the tests

```
python -m pytest -q -p no:cacheprovider tests --ignore=tests/test_wheel.py
```

This is the command of `.github/workflows/tests.yml`. `tests/test_wheel.py` builds a wheel and needs the review app built
first. A test that needs a package that is not installed is skipped and says so. Add a test with every change in behaviour,
and see it fail against the old code before you rely on it.

## The measurement code

`src/tissuetie/align.py`, `offsets.py`, `polish.py`, `keypoints.py` and `propose/` decide what a tier is. Change them only
with the guards run: `tests/test_measurement.py` (the statistic and the tier rules), `tests/test_locked_geometry.py` (the report
windows never choose the geometry and are read once), `tests/test_alignment_null.py` (independent landmarks are almost never
within a limit), `tests/test_evidence.py` and `tests/test_search_rules.py`. A threshold changes with a measurement that chose it, and `docs/MEASUREMENT.md` is updated in the same
change. The benchmark was run with the code frozen at one commit; an edit does not regenerate it.

## Report a wrong result

Open an issue with:

- the output of `tissuetie --version` and the command line you ran (without paths you want to keep private);
- the section's `transform.json` and `measurement.json` from the project folder, and its `overlay.jpg`; these hold the tier,
  the error, the windows and the reasons, and they record absolute input paths and the operating-system user name, so
  edit those before you send them (`docs/PROJECTS.md`);
- the platform and the unit of the layer (Xenium, Visium, Visium HD; cells, spots, bins) and the pixel size you gave;
- what you expected and how you know it (a landmark pair, the vendor's own alignment, the picture).

A wrong tier (a certified section that is visibly off, or a refusal of a section that is aligned) is the most useful report.
Data you cannot share can be described; a small synthetic case that shows the same behaviour is better still.

## Style

- Plain Python, standard library and the dependencies in `pyproject.toml`; numpy and pandas idioms as in the code around
  your change. Copy the pattern of the neighbouring module and make a targeted edit.
- No explanatory comments in source: the reason for a rule goes in `docs/MEASUREMENT.md`, a docstring only where an interface
  needs one, and the commit message.
- Names say what a value is and its unit (`residual_um`, `he_um_per_px`). Coordinates are in micrometres unless the name
  ends in `_px`.
- Documentation sentences are plain and in the present tense; every number is traceable to a file.
- A commit message is one sentence saying what is now true.

## Licence

By contributing you agree that your contribution is licensed under the BSD 3-Clause licence of the project (`LICENSE`).
