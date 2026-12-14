#!/bin/sh
set -eu

if ! command -v tissuetie >/dev/null 2>&1; then
    echo "tissuetie is not on the PATH. From a checkout run: pip install -e \".[app]\"" >&2
    exit 1
fi

WORK="${1:-$(mktemp -d)}"
mkdir -p "$WORK"
cd "$WORK"

tissuetie demo demo_sample
tissuetie align demo_sample/cells --image demo_sample/slide.ome.tiff --out demo_sample/project --section cells
tissuetie align demo_sample/visium --image demo_sample/slide.ome.tiff --out demo_sample/project --section spots
tissuetie export demo_sample/project --kind summary

echo
echo "Outputs are in $WORK/demo_sample"
echo "  sample data:   $WORK/demo_sample/slide.ome.tiff, cells/, visium/"
echo "  project:       $WORK/demo_sample/project/project.json"
echo "  per section:   $WORK/demo_sample/project/sections/<section>/layer/{transform.json,measurement.json,overlay.jpg}"
echo "  summary table: $WORK/demo_sample/project/exports/summary.tsv"
echo "Review the result in a browser with: tissuetie serve $WORK/demo_sample/project (needs the review app, see README)"
