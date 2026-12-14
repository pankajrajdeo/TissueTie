# Documentation

One line per document, grouped by what you want to do. Paths are relative to this folder.

## Use the tool

- [TUTORIAL.md](TUTORIAL.md): align the synthetic sample that `tissuetie demo` writes and read each line of the output.
- [TUTORIAL_XENIUM.md](TUTORIAL_XENIUM.md): the same steps on one public 10x Xenium section (download, check the shipped alignment, align, the report, SpatialData); run once on the cluster, with the output of each command; the download and SpatialData steps were not run.
- [INSTALL.md](INSTALL.md): supported Python versions, the optional extras, tested environments, building the review app and a wheel.
- [PROJECTS.md](PROJECTS.md): what a run writes into the project folder, the review step, reproducible runs and what an audit record holds before you share it.
- [TIERS.md](TIERS.md): what each tier permits for cells, spots and bins, and why alignment error matters.
- [PYTHON.md](PYTHON.md): the Python names that mirror the command line.
- [../examples/README.md](../examples/README.md): a runnable example that needs no download.

## File formats and the measurement

- [FORMATS.md](FORMATS.md): what each vendor file maps, in which units and frame, and the measurement that settled it.
- [MEASUREMENT.md](MEASUREMENT.md): the windows, the three roles, the statistic, the tier rules and where every threshold comes from.
- [MODELS.md](MODELS.md): the models considered for the package, their licences and the default configuration.

## Use the output in other tools

- [recipes/README.md](recipes/README.md): the convention every recipe uses and a table of the recipes below.
- [recipes/scanpy.md](recipes/scanpy.md), [squidpy.md](recipes/squidpy.md), [spatialdata.md](recipes/spatialdata.md): AnnData, squidpy and SpatialData.
- [recipes/napari.md](recipes/napari.md), [qupath.md](recipes/qupath.md), [xenium_explorer.md](recipes/xenium_explorer.md): viewers.
- [recipes/r.md](recipes/r.md): Seurat, Giotto and SpatialFeatureExperiment.
- [recipes/tiles.md](recipes/tiles.md): image tiles paired with molecules for model training.
- [recipes/batch.md](recipes/batch.md): a folder of sections with a shell loop, Snakemake or Nextflow.

## The review app and its API

- [API.md](API.md): the HTTP contract between the review app and `tissuetie serve`.
- [../web/DESIGN.md](../web/DESIGN.md): the design rules of the review app.

## The benchmark code

- [REPRODUCING.md](REPRODUCING.md): what the benchmark folders hold, how the job scripts are generated and run, and which inputs come from `benchmarks/DATA_SOURCES.tsv`.
- [../benchmarks/README.md](../benchmarks/README.md) and [../benchmarks/DESIGN.md](../benchmarks/DESIGN.md): the benchmark folders and what is measured.
- [../benchmarks/DATA_SOURCES.tsv](../benchmarks/DATA_SOURCES.tsv) and [../benchmarks/PROVENANCE_AUDIT.md](../benchmarks/PROVENANCE_AUDIT.md): where each dataset comes from, its licence and what may be published.

## Other tools

- [LANDSCAPE.md](LANDSCAPE.md): other tools that align an image to spatial molecular data, their licences and what each does.

## Licences

- [../LICENSE](../LICENSE): BSD 3-Clause, for the software.
- [THIRD_PARTY_LICENCES.md](THIRD_PARTY_LICENCES.md): the licence of every dependency.
- [DATA_LICENCES.md](DATA_LICENCES.md): the licences of the benchmark datasets and what is published from them.
- [../web/LICENSES.md](../web/LICENSES.md): the licences of what the review app uses.

## Development

- [../CONTRIBUTING.md](../CONTRIBUTING.md) and [../CHANGELOG.md](../CHANGELOG.md).
- [RELEASING.md](RELEASING.md): the one-time Zenodo and PyPI setup, and the steps of a release in order.
- [EXTRACTION.md](EXTRACTION.md): how the alignment library was moved out of the project it started in.
