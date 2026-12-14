# A folder of sections: shell loop, Snakemake, Nextflow

Convention: the runs write one project folder; its summary table has one row per section and layer with the tier, the
error in micrometres on tissue the fit did not see (`docs/API.md`, summary columns). A section without a tier is not
joined to its image: it is listed in that table as `pending`, so filter on `tier` before you use a section.

## You need

- A folder `data/` with, for each section, a table of cells `data/<section>.csv` (columns `x` and `y` in micrometres) and
  its image `data/<section>.ome.tiff`. Other inputs (a Space Ranger folder, `--reference`, `--alignment`) change only the
  `tissuetie align` line.
- `tissuetie` on the `PATH` of the job. All sections go into one project folder, `project/`: `project/project.json` and
  `project/summary.tsv` are written under a lock, so runs side by side on one machine can share it.

## Shell loop

```bash
mkdir -p project
ls data/*.csv | xargs -P 2 -I{} sh -c 'section=$(basename {} .csv)
  tissuetie align {} --image "data/$section.ome.tiff" --unit cells --pairing same_section \
    --section "$section" --out project || echo "$section" >> failed.txt'
```

`-P 2` runs two sections at once; raise it, or put a scheduler array job around the `tissuetie align` line. The summary
of every section, with one header, is `project/summary.tsv`.

## Snakemake

`Snakefile`:

```snakemake
SECTIONS = glob_wildcards("data/{section}.csv").section

rule all:
    input: expand("project/sections/{section}/layer/transform.json", section=SECTIONS)

rule align:
    input: table="data/{section}.csv", image="data/{section}.ome.tiff"
    output: "project/sections/{section}/layer/transform.json"
    threads: 2
    shell:
        "tissuetie --threads {threads} align {input.table} --image {input.image} --unit cells "
        "--pairing same_section --section {wildcards.section} --out project"
```

Run with `snakemake -c 4`; the summary is `project/summary.tsv`.

## Nextflow

Untested: Nextflow is not installed on the machine that wrote this recipe, and could not be installed from there. The file
below was checked only for balanced braces and for the same `tissuetie align` arguments as the tested loop.

`main.nf`:

```nextflow untested
nextflow.enable.dsl = 2

process ALIGN {
    cpus 2
    publishDir "projects", mode: "copy"

    input:
    tuple val(section), path(table), path(image)

    output:
    path section

    script:
    """
    tissuetie --threads ${task.cpus} align ${table} --image ${image} --unit cells --pairing same_section --section ${section} --out ${section}
    """
}

workflow {
    sections = Channel.fromPath("data/*.csv").map { t -> tuple(t.baseName, t, file("data/${t.baseName}.ome.tiff")) }
    ALIGN(sections)
    ALIGN.out.map { project -> project.resolve("summary.tsv") }
        .collectFile(name: "summary_all.tsv", keepHeader: true, skip: 1, storeDir: ".")
}
```

Run with `nextflow run main.nf`.

## You get

- `project/`: one project folder for the whole batch (open it with `tissuetie serve project`).
- `project/summary.tsv`: the summary row of every section, one header. Under Nextflow each task writes its own project
  folder instead (`projects/<section>/`), and the `collectFile` step joins their summaries.

## What it does not do

- `project.json` records each input path as given and as resolved to an absolute path, and a reader falls back from one to
  the other. Under Nextflow the paths are the task's staged links, so keep the work directory until you have exported, or
  copy the inputs next to the projects.
- The lock is advisory (`fcntl`) and holds on one machine or a file system that honours `flock`. Jobs on several nodes
  writing to one network folder are not covered: give each node its own project folder.
- Nextflow tasks run in separate work directories, so they cannot share a project folder; there is no command that merges
  project folders.
- A failed `align` stops the Snakemake and Nextflow runs; the loop notes the section in `failed.txt` and goes on.
