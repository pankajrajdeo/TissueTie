#!/bin/bash
set -e
ROW=$1; VARIANT=${2:-main}; FLAGS=${3:-}; COMMIT=${TT_COMMIT:-30185ac}
B=<projects>/LungMAP_Histopathology/deploy/cluster/bmi
HERE=$(cd "$(dirname "$0")" && pwd)
R=<work>/lung_proof
read MEM WALL < <(python3 - "$HERE/sections.tsv" "$ROW" <<'P'
import csv, sys
for r in csv.DictReader(open(sys.argv[1]), delimiter="\t"):
    if f"{r['set']}/{r['section']}" == sys.argv[2]:
        print(r["mem_mb"], r["wall"])
P
)
JOB=$(echo "tt_lung_${ROW}_${VARIANT}" | tr '/' '_' | cut -c1-60)
T=$(mktemp)
sed -e "s|__JOB__|$JOB|g" -e "s|__MEM__|$MEM|g" -e "s|__WALL__|$WALL|g" -e "s|__ROW__|$ROW|g" -e "s|__VARIANT__|$VARIANT|g" -e "s|__FLAGS__|$FLAGS|g" -e "s|__COMMIT__|$COMMIT|g" "$HERE/jobs/section.bsub" > "$T"
$B put "$T" $R/code/$JOB.bsub > /dev/null
rm -f "$T"
$B ssh "cd $R && bsub < code/$JOB.bsub"
