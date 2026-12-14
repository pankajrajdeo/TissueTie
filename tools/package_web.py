import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser(description="Copy the built review app into the package so a wheel carries it.")
    ap.add_argument("--build", action="store_true", help="run `pnpm --dir web install --frozen-lockfile` and `pnpm --dir web build` first")
    ap.add_argument("--keep-maps", action="store_true", help="keep the source maps (about half the size)")
    args = ap.parse_args()
    if args.build:
        if shutil.which("pnpm") is None:
            print("pnpm was not found. Building the review app needs Node 18 or newer and pnpm (https://pnpm.io/installation).",
                  file=sys.stderr)
            return 2
        subprocess.run(["pnpm", "--dir", str(ROOT / "web"), "install", "--frozen-lockfile"], check=True)
        subprocess.run(["pnpm", "--dir", str(ROOT / "web"), "build"], check=True)
    dist = ROOT / "web" / "dist"
    if not (dist / "index.html").is_file():
        print(f"{dist} holds no index.html. Run `pnpm --dir web install --frozen-lockfile && pnpm --dir web build`, "
              "or pass --build.", file=sys.stderr)
        return 2
    target = ROOT / "src" / "tissuetie" / "serve" / "static"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(dist, target, ignore=None if args.keep_maps else shutil.ignore_patterns("*.map"))
    size = sum(f.stat().st_size for f in target.rglob("*") if f.is_file())
    print(f"{target}: {size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
