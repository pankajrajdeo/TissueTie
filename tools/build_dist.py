import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import venv
import zipfile
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/pankajrajdeo/TissueTie"
RAW = "https://raw.githubusercontent.com/pankajrajdeo/TissueTie"
STATIC = "tissuetie/serve/static/"
FORBIDDEN = ("results/", "benchmarks/", "local_data/", "web/node_modules/")
SIZE_LIMIT = 5_000_000
NOT_COPIED = (".git", "node_modules", "local_data", "dist", "dist_release", "build", "__pycache__", "scratch", ".venv", "*.egg-info")
TIERS = "nucleus_verified|tissue_verified|region_level|pending"

ABSOLUTE = re.compile(r"^(?:[A-Za-z][A-Za-z0-9+.-]*:|//|#)")
LINK = re.compile(r"(!?)\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\((\s*)([^)\s]+)((?:\s+\"[^\"]*\")?\s*\))")
ATTRIBUTE = re.compile(r"""\b(src|srcset|href)=(["'])(.*?)\2""")
REFERENCE = re.compile(r"^(\s{0,3}\[[^\]]+\]:\s*)(\S+)")
INLINE_CODE = re.compile(r"`[^`\n]*`")
FENCE = re.compile(r"^\s{0,3}(```|~~~)")


class BuildError(Exception):
    pass


def absolute_readme(text, version):
    blob = f"{REPO}/blob/v{version}/"
    raw = f"{RAW}/v{version}/"
    count = 0

    def pin(target, base):
        nonlocal count
        if not target or ABSOLUTE.match(target):
            return target
        count += 1
        return urljoin(base, target.lstrip("/"))

    def link(m):
        bang, label, space, target, rest = m.groups()
        label = LINK.sub(link, label)
        return f"{bang}[{label}]({space}{pin(target, raw if bang else blob)}{rest}"

    def attribute(m):
        name, quote, value = m.groups()
        if name == "srcset":
            candidates = []
            for candidate in value.split(","):
                url, _, descriptor = candidate.strip().partition(" ")
                candidates.append(" ".join(part for part in (pin(url, raw), descriptor.strip()) if part))
            value = ", ".join(candidates)
        else:
            value = pin(value, raw if name == "src" else blob)
        return f"{name}={quote}{value}{quote}"

    out, fenced = [], False
    for line in text.split("\n"):
        if FENCE.match(line):
            fenced = not fenced
            out.append(line)
            continue
        if fenced:
            out.append(line)
            continue
        codes = []

        def hide(m):
            codes.append(m.group(0))
            return f"\x00{len(codes) - 1}\x00"

        line = INLINE_CODE.sub(hide, line)
        line = LINK.sub(link, line)
        line = ATTRIBUTE.sub(attribute, line)
        line = REFERENCE.sub(lambda m: m.group(1) + pin(m.group(2), blob), line)
        out.append(re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], line))
    return "\n".join(out), count


def tag_problem(version, ref_type, ref_name):
    if ref_type == "tag" and ref_name != f"v{version}":
        return f"the tag is {ref_name} but the source is version {version}; the tag must be v{version}"
    return None


def wheel_problems(names):
    problems = []
    if f"{STATIC}index.html" not in names:
        problems.append(f"the wheel holds no {STATIC}index.html: build the review app first (python tools/package_web.py --build)")
    if not any(n.startswith(f"{STATIC}assets/") and not n.endswith("/") for n in names):
        problems.append(f"the wheel holds no file under {STATIC}assets/: the review app build is incomplete")
    return problems


def sdist_problems(members):
    problems = []
    for name, size in members:
        relative = name.split("/", 1)[1] if "/" in name else name
        folder = next((f for f in FORBIDDEN if f"/{f}" in f"/{relative}"), None)
        if folder:
            problems.append(f"the sdist holds {relative}, which is under {folder}")
        elif size > SIZE_LIMIT:
            problems.append(f"the sdist holds {relative} at {size / 1e6:.1f} MB; no file may be over {SIZE_LIMIT / 1e6:.0f} MB")
    return problems


def verdict_line(stdout):
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    if lines and re.match(rf"^\S+: ({TIERS})\b", lines[-1]):
        return lines[-1]
    return None


def source_version(root):
    found = re.search(r'^__version__ = "([^"]+)"', (root / "src" / "tissuetie" / "__init__.py").read_text(), re.M)
    if not found:
        raise BuildError("src/tissuetie/__init__.py has no __version__ line")
    return found.group(1)


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def stage_tree(root, stage, version):
    if not (root / "src" / "tissuetie" / "serve" / "static" / "index.html").is_file():
        raise BuildError("the review app is not built: run python tools/package_web.py --build first")
    shutil.copytree(root, stage, ignore=shutil.ignore_patterns(*NOT_COPIED))
    readme, count = absolute_readme((root / "README.md").read_text(), version)
    (stage / "README.md").write_text(readme)
    return count


def build(stage, out):
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("tissuetie-*"):
        old.unlink()
    done = subprocess.run([sys.executable, "-m", "build", "--outdir", str(out), str(stage)])
    if done.returncode != 0:
        raise BuildError("python -m build failed; its output is above")
    wheels, sdists = sorted(out.glob("tissuetie-*.whl")), sorted(out.glob("tissuetie-*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise BuildError(f"expected one wheel and one sdist in {out}, found {[p.name for p in wheels + sdists]}")
    return wheels[0], sdists[0]


def metadata_version(text):
    found = re.search(r"^Version: (.+)$", text, re.M)
    return found.group(1).strip() if found else None


def check_files(wheel, sdist, version):
    if wheel.name != f"tissuetie-{version}-py3-none-any.whl":
        raise BuildError(f"the wheel is named {wheel.name}, not tissuetie-{version}-py3-none-any.whl")
    if sdist.name != f"tissuetie-{version}.tar.gz":
        raise BuildError(f"the sdist is named {sdist.name}, not tissuetie-{version}.tar.gz")
    with zipfile.ZipFile(wheel) as z:
        names = z.namelist()
        meta = next((n for n in names if n.endswith(".dist-info/METADATA")), None)
        if meta is None:
            raise BuildError("the wheel has no METADATA")
        metadata = z.read(meta).decode()
    problems = wheel_problems(names)
    if metadata_version(metadata) != version:
        problems.append(f"the wheel metadata says version {metadata_version(metadata)}, the source says {version}")
    description = metadata.split("\n\n", 1)[1] if "\n\n" in metadata else ""
    leftover = absolute_readme(description, version)[1]
    if leftover:
        problems.append(f"the packaged README still has {leftover} relative links or images")
    with tarfile.open(sdist) as t:
        members = [(m.name, m.size) for m in t.getmembers() if m.isfile()]
        info = t.extractfile(f"tissuetie-{version}/PKG-INFO").read().decode()
    if metadata_version(info) != version:
        problems.append(f"the sdist PKG-INFO says version {metadata_version(info)}, the source says {version}")
    problems += sdist_problems(members)
    if problems:
        raise BuildError("\n".join(problems))
    top = sorted({name.split("/")[1] for name, _ in members})
    has_app = any(name.endswith(f"/src/{STATIC}index.html") for name, _ in members)
    return members, top, has_app


def twine_check(files):
    done = run([sys.executable, "-m", "twine", "check", "--strict", *map(str, files)])
    print(done.stdout.strip())
    if done.returncode != 0:
        raise BuildError("twine check --strict failed:\n" + done.stdout + done.stderr)


def fresh_install(wheel, version):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    windows = os.name == "nt"
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        venv.EnvBuilder(with_pip=True).create(tmp / "env")
        bin_dir = tmp / "env" / ("Scripts" if windows else "bin")
        py, exe = bin_dir / ("python.exe" if windows else "python"), bin_dir / ("tissuetie.exe" if windows else "tissuetie")
        done = run([str(py), "-m", "pip", "install", "--quiet", f"{wheel}[app]"], cwd=tmp, env=env)
        if done.returncode != 0:
            raise BuildError("the wheel did not install into a fresh environment:\n" + done.stderr[-1500:])
        done = run([str(py), "-c", "import tissuetie; print(tissuetie.__version__)"], cwd=tmp, env=env)
        if done.returncode != 0 or done.stdout.strip() != version:
            raise BuildError(f"the installed package reports {done.stdout.strip()!r}, not {version}:\n{done.stderr[-800:]}")
        done = run([str(exe), "--help"], cwd=tmp, env=env)
        if done.returncode != 0:
            raise BuildError("tissuetie --help failed:\n" + done.stderr[-800:])
        done = run([str(exe), "demo", str(tmp / "demo")], cwd=tmp, env=env)
        if done.returncode != 0:
            raise BuildError("tissuetie demo failed:\n" + done.stderr[-800:])
        first = next((line.strip() for line in done.stdout.splitlines() if line.strip().startswith("tissuetie align ")), None)
        if first is None:
            raise BuildError("tissuetie demo printed no align command:\n" + done.stdout[-800:])
        done = run([str(exe), *shlex.split(first, posix=not windows)[1:]], cwd=tmp, env=env)
        if done.returncode != 0:
            raise BuildError("the align command that demo printed failed:\n" + done.stderr[-1200:])
        verdict = verdict_line(done.stdout)
        if verdict is None:
            raise BuildError("the align command ended without a verdict line; its output was:\n" + done.stdout[-800:])
        return verdict


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the sdist and the wheel from a copy of this tree and check them.")
    ap.add_argument("--out", type=Path, default=ROOT / "dist", help="where the sdist and the wheel are written (default: dist)")
    args = ap.parse_args(argv)
    try:
        version = source_version(ROOT)
        problem = tag_problem(version, os.environ.get("GITHUB_REF_TYPE", ""), os.environ.get("GITHUB_REF_NAME", ""))
        if problem:
            raise BuildError(problem)
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "tissuetie_build"
            rewritten = stage_tree(ROOT, stage, version)
            print(f"README: {rewritten} relative links and images rewritten to absolute URLs for v{version}")
            wheel, sdist = build(stage, args.out.resolve())
        members, top, has_app = check_files(wheel, sdist, version)
        twine_check([wheel, sdist])
        verdict = fresh_install(wheel, version)
    except BuildError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"wheel: {wheel.name} ({wheel.stat().st_size / 1e6:.2f} MB)")
    print(f"sdist: {sdist.name} ({sdist.stat().st_size / 1e6:.2f} MB), {len(members)} files, largest {max(s for _, s in members) / 1e6:.2f} MB")
    print("sdist top level: " + ", ".join(top))
    print("the sdist carries the built review app and the wheel is built from it" if has_app
          else "the sdist does not carry the built review app")
    print(f"fresh environment: installed with [app], version {version}, help and demo ran")
    print(f"verdict line: {verdict}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
