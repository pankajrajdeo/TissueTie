# Install: tested environments, extras and the review app

Python 3.11 to 3.13. The ranges are in `pyproject.toml` and were tested on 10 December 2026 on macOS (Intel) in two
environments: the oldest allowed versions of every dependency, Python 3.11 (`requirements-oldest.txt`: numpy 1.26.0,
scipy 1.11.1, pandas 2.2.0, pillow 10.1.0, tifffile 2025.5.21, zarr 3.0.8, imagecodecs 2023.9.18, pydantic 2.5.0,
opencv-python-headless 4.8.0.76, pyarrow 14.0.0, threadpoolctl 3.1.0), and current releases, Python 3.13 (numpy 2.5.5,
scipy 1.18.1, pandas 3.1.2, pillow 13.0.0, tifffile 2026.11.26, zarr 3.4.2, opencv 5.1.0.95, pydantic 2.14.4). The lower
bounds for tifffile and zarr are the first versions that work together (older tifffile cannot be opened by zarr 3) and
skip the releases zarr withdrew. Upper bounds are open: a future release may break it. Continuous integration runs Linux, macOS and Windows on Python 3.11, 3.12 and 3.13 on every push to `main` and every pull request.

**Windows.** TissueTie runs on Windows with Python 3.11 to 3.13. The test suite passed on the GitHub Actions `windows-latest`
runner with each of the three Python versions on 14 December 2026, in an environment made with `pip install -e ".[app,test]"`.
That run did not exercise the `elastic`, `h5ad` and `anndata` extras (their tests are skipped there because the packages are not
installed), building and opening the review app in a browser, or the recipes that need R, napari, spatialdata, scanpy or
snakemake. No Windows machine other than that runner was used. Changes made for Windows:

- The pyramid writer, and with it `tissuetie demo`, now releases its memory maps of the level work files before it
  removes them. Windows refuses to remove a file that is still mapped.
- Writes to one project from two processes are locked with `msvcrt` where `fcntl` does not exist, so two processes no longer
  overwrite each other's sections.
- The commands that `tissuetie demo` prints quote paths with double quotes on Windows, which `cmd` and PowerShell accept.
  Paths are printed with backslashes there.
- The tests that run the shell blocks of the tutorial and the recipes use Git Bash on Windows and are skipped on a Windows
  machine without it. The commands themselves do not need a POSIX shell.

Nothing changes on Linux and macOS: `demo` and the two `align` commands it prints give the same transforms, measurements and
summary table before and after these changes, apart from times, durations, memory figures, the version string and the random
identifier inside the slide's OME header.

**Known issue with OpenCV 5.** With opencv 5.1 the optional non-rigid refinement is not chosen on the test suite's synthetic
smooth deformation: the image-feature placement is kept and the section is reported with that placement's measured error. The
test is marked as an expected failure under OpenCV 5 and passes with OpenCV 4.11. The benchmark was run with opencv 5.1, so
its numbers include this behaviour.

```
pip install tissuetie            # the library and the command line
pip install "tissuetie[app]"     # adds `serve`
pip install "tissuetie[elastic]" # adds the non-rigid refinement (itk-elastix)
pip install "tissuetie[h5ad]"    # adds AnnData .h5ad files (h5py)
pip install "tissuetie[anndata]" # adds `export --kind anndata` (anndata)
pip install "tissuetie[spatialdata]" # adds `export --kind spatialdata` (spatialdata)
pip install "tissuetie[all]"     # every extra above
```

The wheel on PyPI carries the built review app, and so does the source archive there, so neither needs Node or pnpm.
From a checkout, for development:

```
pip install -e .            # the library and the command line
pip install -e ".[app]"     # adds `serve`
pip install -e ".[elastic]" # adds the non-rigid refinement (itk-elastix)
pip install -e ".[h5ad]"    # adds AnnData .h5ad files (h5py)
pip install -e ".[anndata]" # adds `export --kind anndata` (anndata)
pip install -e ".[spatialdata]" # adds `export --kind spatialdata` (spatialdata)
pip install -e ".[all]"     # every extra above
```

The `anndata` extra holds pandas below 3 (anndata 0.12 requires it), so installing it into an environment with pandas 3
downgrades pandas. The `elastic` extra is the large one: it adds about 0.9 GB of ITK libraries on disk.

Node 18 or newer and pnpm are needed only to build the review app from a checkout; nothing else here uses them. The app is
React and is built once; a wheel carries the build, a checkout does not:

```
python tools/package_web.py --build      # pnpm install --frozen-lockfile and build in web/, then copy web/dist into src/tissuetie/serve/static (not in git)
```

To build a wheel and a source archive from a checkout (the review app is built first, so the wheel carries it):

```
python tools/package_web.py --build
uv build            # or: python -m build
```

`tissuetie serve` uses `src/tissuetie/serve/static` when it exists and otherwise `web/dist`; with neither it stops and says
how to build. A wheel built after `package_web.py` serves the app without `--static`.
