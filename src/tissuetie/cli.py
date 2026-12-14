import argparse
import re
import shlex
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from . import __version__, advice, audit, config, memory, report, threads, verdict
from .apply import PENDING_FLAG, ApplyError, apply_table
from .hints import install_hint
from .inputs import InputError
from .project import PROJECT_FILE, ProjectError, export, read_project
from .propose import elastic, readers
from .pyramid import PixelSizeError
from .settings import Settings
from .workflow import align_pair, check_pair, stem

SIGNED_LIST = re.compile(r"^-(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?(?:,\s*[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?){5}$")
LIMIT_KEYS = {"limits.nucleus_um": "nucleus_residual_um", "limits.tissue_um": "tissue_residual_um"}


def _settings(pairs, project=None) -> Settings:
    lim = config.limits(Path(project) if project else None)
    out = Settings(nucleus_residual_um=lim["nucleus_um"], tissue_residual_um=lim["tissue_um"])
    for item in pairs or ():
        key, _, value = item.partition("=")
        if key not in LIMIT_KEYS:
            raise ValueError(f"--set takes {', '.join(sorted(LIMIT_KEYS))}, not {key!r}")
        try:
            out = replace(out, **{LIMIT_KEYS[key]: float(value)})
        except ValueError:
            raise ValueError(f"--set {key}= needs a number, got {value!r}") from None
    return out


def _fresh_folder(out) -> None:
    folder = Path(out)
    if folder.is_dir() and not (folder / PROJECT_FILE).is_file() and any(p.name != ".DS_Store" for p in folder.iterdir()):
        raise ProjectError(f"{out} is not empty and holds no TissueTie project. Give a new or empty folder, or the folder of an "
                           "existing project.")


def _already_in(out, section: str, layer: str) -> bool:
    try:
        return any((p["section"], p["layer"]) == (section, layer) for p in read_project(Path(out))["pairs"])
    except (ProjectError, ValueError, KeyError, OSError):
        return False


def demo_command(args) -> int:
    from .demo import CELLS, SLIDE, SPOTS, write_demo

    made = write_demo(args.folder)
    quote = (lambda text: subprocess.list2cmdline([text])) if sys.platform == "win32" else shlex.quote
    q = lambda *parts: quote(str(Path(args.folder, *parts)))
    print(f"Wrote a synthetic sample ({made['megabytes']:.1f} MB) in {args.folder}: {SLIDE}, a synthetic H&E slide with its pixel size; "
          f"{CELLS}/, {made['n_cells']} cells with their nucleus positions; {SPOTS}/, {made['n_spots']} spots in a Space Ranger folder.")
    print("It is made-up tissue, so use it to learn the commands, not to judge the tool. Next, run these:")
    print(f"  tissuetie align {q(CELLS)} --image {q(SLIDE)} --out {q('project')} --section cells")
    print(f"  tissuetie align {q(SPOTS)} --image {q(SLIDE)} --out {q('project')} --section spots")
    print(f"  tissuetie serve {q('project')}")
    return 0


def align_command(args) -> int:
    if args.elastic and not elastic.available():
        raise InputError(f"--elastic runs the non-rigid refinement, which needs the elastic extra and it is not installed. "
                         f"Install it with {install_hint('elastic')}, or leave --elastic out.")
    _fresh_folder(args.out)
    section = args.section or stem(Path(args.image))
    if _already_in(args.out, section, args.layer or "layer"):
        print(f"section {section} is already in this project: aligned again; the previous result is kept in the history.",
              file=sys.stderr)
    doc = align_pair(args.out, molecular=args.molecular, image=args.image, settings=_settings(args.set, args.out),
                     um_per_px=args.um_per_px, reference=args.reference, reference_um_per_px=args.reference_um_per_px,
                     reference_kind=args.reference_kind, alignment=args.alignment, platform=args.platform,
                     unit=args.unit, pairing=args.pairing, section=args.section, layer=args.layer,
                     subject=args.subject, group=args.group, elastic=args.elastic, seed=args.seed,
                     why=args.why, table=args.table, scalefactors=args.scalefactors, coordinate_um_per_px=args.coordinate_um_per_px, bin_size=args.bin_size, overlay=not args.no_overlay, hash_mode=args.hash, hash_limit_gb=args.hash_limit_gb,
                     pixel_size_confirmed=args.pixel_size_confirmed)
    print(verdict.align_line(doc))
    for line in verdict.align_details(doc):
        print(f"  {line}")
    for step in advice.for_pair(args.out, doc["section"], doc["layer"], doc):
        print(f"Next: {step}")
    print(f"written to {Path(args.out).resolve()}", file=sys.stderr)
    if args.report:
        path = report.write_project_report(args.out, args.report, [(doc["section"], doc["layer"])])
        print(f"report written to {path.resolve()}", file=sys.stderr)
    return 0


def check_command(args) -> int:
    if args.transform is not None and args.alignment is not None:
        raise InputError("The transform was given twice, as TRANSFORM and with --alignment. Give it once.")
    r = check_pair(args.transform if args.transform is not None else args.alignment, molecular=args.molecular, image=args.image, settings=_settings(args.set), um_per_px=args.um_per_px,
                   reference=args.reference, reference_um_per_px=args.reference_um_per_px,
                   reference_kind=args.reference_kind, platform=args.platform, unit=args.unit, pairing=args.pairing,
                   section=args.section, layer=args.layer, seed=args.seed, table=args.table, scalefactors=args.scalefactors,
                   coordinate_um_per_px=args.coordinate_um_per_px, bin_size=args.bin_size, **({"detail": True} if args.report else {}))
    verified = r["tier"] in ("nucleus_verified", "tissue_verified")
    print(verdict.check_line(r))
    for line in verdict.check_details(r):
        print(f"  {line}")
    for step in advice.next_steps(r):
        print(f"Next: {step}")
    if args.report:
        options = {"--um-per-px": args.um_per_px, "--reference": args.reference and Path(args.reference).name,
                   "--reference-um-per-px": args.reference_um_per_px, "--reference-kind": args.reference_kind, "--platform": args.platform,
                   "--unit": args.unit, "--pairing": args.pairing, "--scalefactors": args.scalefactors and Path(args.scalefactors).name,
                   "--table": args.table, "--bin-size": args.bin_size, "--coordinate-um-per-px": args.coordinate_um_per_px,
                   "--seed": args.seed}
        path = report.write(args.report, [report.view_from_check(r, options)], f"TissueTie quality report: {r['section']}/{r['layer']}")
        print(f"report written to {path.resolve()}", file=sys.stderr)
    return 0 if verified else 1


def apply_command(args) -> int:
    out, sidecar = apply_table(Path(args.project), Path(args.table), args.out, section=args.section, layer=args.layer,
                               inverse=args.inverse, x=args.x, y=args.y, unit=args.unit, um_per_px=args.um_per_px,
                               allow_pending=args.use_pending_section_anyway, log=lambda m: print(m, file=sys.stderr))
    print(out)
    print(sidecar, file=sys.stderr)
    return 0


def export_command(args) -> int:
    files = export(Path(args.project), args.kind, args.out, sections=args.section, fixed_um_per_px=args.fixed_um_per_px,
                   table_format=args.format, log=lambda m: print(m, file=sys.stderr))
    for f in files:
        print(f)
    return 0


def serve_command(args) -> int:
    try:
        import fastapi
        import uvicorn
    except ImportError:
        print(f"tissuetie: serve needs the app extra. Install it with {install_hint('app')}.", file=sys.stderr)
        return 2
    from .serve.run import serve
    from .serve.static import StaticMissing, find

    project = args.project_option or args.project
    if args.command == "review" and not project:
        print("tissuetie: review needs a project folder. Give the folder `tissuetie align` wrote.", file=sys.stderr)
        return 2
    if project:
        read_project(Path(project))
    try:
        static = find(args.static)
    except StaticMissing as exc:
        print(f"tissuetie: {exc}", file=sys.stderr)
        return 2
    return serve(port=args.port, static=static, project=Path(project) if project else None, browser=not args.no_browser)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tissuetie", description="Align a tissue image to spatial molecular data and "
                                "measure the error of every section.")
    p.add_argument("--version", action="version", version=f"tissuetie {__version__}")
    p.add_argument("--debug", action="store_true", help="show the stack trace of a failure")
    p.add_argument("--threads", default=None, help="the threads the numerical libraries may use (default: what the machine "
                                                   "grants; 1 is the reproducible setting)")
    sub = p.add_subparsers(dest="command", required=True)
    d = sub.add_parser("demo", help="write a small synthetic sample into a new folder to try the commands on")
    d.add_argument("folder", help="a new or empty folder")
    d.set_defaults(run=demo_command)
    a = sub.add_parser("align", help="propose and measure the frame of one section; writes a project folder")
    a.add_argument("molecular", help="a Space Ranger folder or tissue_positions file, a Xenium folder, a SpatialData .zarr "
                                     "folder or .zarr.zip, an AnnData .h5ad with obsm/spatial, or a cell table with x and y in "
                                     "micrometres (CSV or parquet, gzipped or not)")
    a.add_argument("--image", required=True, help="the tissue image (OME-TIFF pyramid, TIFF, PNG or JPEG)")
    a.add_argument("--out", required=True, help="the project folder; created if absent, never beside the slides")
    a.add_argument("--um-per-px", type=float, default=None, help="the tissue image's pixel size when the file has none")
    a.add_argument("--reference", default=None, help="an image in the molecular layer's own frame")
    a.add_argument("--reference-um-per-px", type=float, default=None)
    a.add_argument("--reference-kind", choices=("brightfield", "fluorescence"), default=None)
    a.add_argument("--alignment", default=None, help="a Loupe alignment JSON, an Explorer matrix or Explorer keypoints")
    a.add_argument("--platform", choices=("visium", "visium_hd", "xenium", "cell_table"), default=None)
    a.add_argument("--unit", choices=("spots", "bins", "cells"), default=None)
    a.add_argument("--pairing", choices=("same_section", "serial_section"), default=None)
    a.add_argument("--scalefactors", default=None, help="the scalefactors_json.json of the positions table (default: the one beside "
                   "it whose name starts as the table's does, for example slide1_2um_scalefactors_json.json)")
    a.add_argument("--table", default=None, help="the table of a SpatialData container that holds the cells, or the library of an AnnData "
                   "file with several (default: the only one, or for tables the only one whose name says cells and not nuclei)")
    a.add_argument("--bin-size", type=float, default=None, help="the bin size in micrometres of a Visium HD folder that holds several "
                     "(default: the finest present)")
    a.add_argument("--coordinate-um-per-px", type=float, default=None, help="micrometres per coordinate unit of an AnnData or "
                     "SpatialData table whose file does not state its unit (1 for micrometres)")
    a.add_argument("--section", default=None, help="section name (default: the image's file name)")
    a.add_argument("--layer", default=None, help="layer name (default: layer)")
    a.add_argument("--subject", default=None)
    a.add_argument("--group", default=None)
    a.add_argument("--by", default=None, help="the name recorded in the project's history and audit trail instead of the "
                   "operating-system user name")
    a.add_argument("--no-overlay", action="store_true", help="do not write the overlay picture of the layer's points on the image "
                   "(sections/<section>/<layer>/overlay.jpg in the project folder)")
    a.add_argument("--elastic", action="store_true", help="try the non-rigid refinement (needs the elastic extra)")
    a.add_argument("--pixel-size-confirmed", action="store_true", help="accept a placement whose implied scale differs by more than "
                   "5 percent from the declared pixel sizes (the refusal says when it applies); use it only when the declared sizes are checked")
    a.add_argument("--seed", type=int, default=0)
    a.add_argument("--why", default=None, help="why this run was made; stored in the section's history (for example when aligning again)")
    a.add_argument("--hash", choices=("auto", "full"), default="auto", help="auto records the SHA-256 of every input and, for a "
                   "file over --hash-limit-gb, a partial hash; full hashes whole files")
    a.add_argument("--hash-limit-gb", type=float, default=2.0, help="the size above which auto hashes only the first and last 64 MB")
    a.add_argument("--set", action="append", metavar="KEY=VALUE", help="limits.nucleus_um or limits.tissue_um")
    a.add_argument("--report", default=None, metavar="FILE.html", help="also write one self-contained HTML quality report of this "
                   "section: the tier, the three numbers with their limits, the window map, the overlay, the reasons and what was checked")
    a.set_defaults(run=align_command)
    e = sub.add_parser("export", help="write transforms, the Xenium Explorer matrix, a SpatialData object, the summary or the HTML quality report of a project")
    e.add_argument("project", help="a project folder written by `tissuetie align`")
    e.add_argument("--kind", required=True, choices=("transforms", "explorer_csv", "anndata", "geojson", "spatialdata", "summary", "report"))
    e.add_argument("--out", default=None, help="where to write (default: <project>/exports)")
    e.add_argument("--section", action="append", default=None)
    e.add_argument("--fixed-um-per-px", type=float, default=None, help="pixel size of the Xenium morphology image")
    e.add_argument("--format", choices=("tsv", "csv", "json"), default="tsv")
    e.set_defaults(run=export_command)
    c = sub.add_parser("check", help="measure a transform that already exists; exit 0 when it is verified, 1 when not")
    c.add_argument("transform", nargs="?", default=None, help="a TissueTie transform.json, a Xenium Explorer alignment CSV, or six numbers "
                                     "a,b,tx,c,d,ty (layer micrometres to tissue micrometres); a list whose first number is "
                                     "negative is accepted as one argument, quoted as \"-0.5,0,10,0,0.5,20\" or after --. Left out, "
                                     "when --molecular is a Xenium output folder, the one *imagealignment.csv in that folder, "
                                     "else beside the image, is checked; none or several is refused with what was found")
    c.add_argument("--alignment", default=None, help="the Explorer alignment CSV (or other transform) to check, the same as giving "
                    "it as TRANSFORM")
    c.add_argument("--molecular", required=True, help="the molecular data, as for `align`")
    c.add_argument("--image", required=True)
    c.add_argument("--um-per-px", type=float, default=None)
    c.add_argument("--reference", default=None)
    c.add_argument("--reference-um-per-px", type=float, default=None)
    c.add_argument("--reference-kind", choices=("brightfield", "fluorescence"), default=None)
    c.add_argument("--platform", choices=("visium", "visium_hd", "xenium", "cell_table"), default=None)
    c.add_argument("--unit", choices=("spots", "bins", "cells"), default=None)
    c.add_argument("--pairing", choices=("same_section", "serial_section"), default=None)
    c.add_argument("--scalefactors", default=None, help="the scalefactors_json.json of the positions table, as for `align`")
    c.add_argument("--table", default=None, help="the table of a SpatialData container or the library of an AnnData file, as for `align`")
    c.add_argument("--bin-size", type=float, default=None, help="the bin size in micrometres of a Visium HD folder that holds several "
                     "(default: the finest present)")
    c.add_argument("--coordinate-um-per-px", type=float, default=None, help="micrometres per coordinate unit of an AnnData or "
                     "SpatialData table whose file does not state its unit (1 for micrometres)")
    c.add_argument("--section", default=None)
    c.add_argument("--layer", default=None)
    c.add_argument("--seed", type=int, default=0)
    c.add_argument("--set", action="append", metavar="KEY=VALUE", help="limits.nucleus_um or limits.tissue_um")
    c.add_argument("--report", default=None, metavar="FILE.html", help="also write one self-contained HTML quality report of this check")
    c.set_defaults(run=check_command)
    ap = sub.add_parser("apply", help="apply a section's stored transform to a table of coordinates")
    ap.add_argument("project", help="a project folder written by `tissuetie align`")
    ap.add_argument("table", help="a CSV, TSV or parquet table of coordinates")
    ap.add_argument("--section", required=True)
    ap.add_argument("--layer", default=None)
    ap.add_argument("--inverse", action="store_true", help="map tissue-image coordinates back to the molecular layer")
    ap.add_argument("--x", default=None, help="the x column (detected for Xenium, Space Ranger and x, y tables)")
    ap.add_argument("--y", default=None)
    ap.add_argument("--unit", choices=("um", "px"), default=None, help="the unit of the input columns (default: detected)")
    ap.add_argument("--um-per-px", type=float, default=None, help="the pixel size of the input frame when the unit is px")
    ap.add_argument("--out", default=None, help="the output table (default: <project>/exports/)")
    ap.add_argument(PENDING_FLAG, action="store_true", help="apply a pending section's transform anyway; its points may be mis-paired")
    ap.set_defaults(run=apply_command)
    for name, text in (("serve", "serve the review app and its API on this machine only and open it in the browser"),
                       ("review", "the same call as serve, with the project folder required")):
        v = sub.add_parser(name, help=text)
        v.add_argument("project", nargs="?", default=None, help="a project folder to open at start")
        v.add_argument("--project", dest="project_option", default=None, help=argparse.SUPPRESS)
        v.add_argument("--port", type=int, default=0, help="the port on 127.0.0.1 (default: a free one)")
        v.add_argument("--static", default=None, help="the review app's build folder (default: the one installed with the package)")
        v.add_argument("--no-browser", action="store_true", help="print the one-time address and do not open the browser")
        v.set_defaults(run=serve_command)
    return p


def main(argv=None) -> int:
    args = parser().parse_args([" " + a if SIGNED_LIST.match(a) else a for a in (argv if argv is not None else sys.argv[1:])])
    try:
        memory.tune()
        threads.configure(args.threads)
        audit.set_command(argv if argv is not None else sys.argv[1:])
        audit.set_by(getattr(args, "by", None))
        return args.run(args)
    except (InputError, ProjectError, ApplyError, PixelSizeError, readers.ReaderError, config.ConfigError, threads.ThreadsError, ValueError, OSError) as exc:
        if args.debug:
            raise
        print(f"tissuetie: {' '.join(str(exc).split())}", file=sys.stderr)
        return 2
    except Exception as exc:
        if args.debug:
            raise
        print(f"tissuetie: the {args.command} step failed unexpectedly ({type(exc).__name__}: {' '.join(str(exc).split())[:200]}). "
              "Run it again with --debug before the command, for example `tissuetie --debug "
              f"{args.command} ...`, and send the stack trace with a report.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
