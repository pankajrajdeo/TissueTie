#!/bin/bash
set -e
ROW=$1; COMMIT=${TT_COMMIT:-30185ac}
B=<projects>/LungMAP_Histopathology/deploy/cluster/bmi
HERE=$(cd "$(dirname "$0")" && pwd)
R=<work>/lung_proof
JOB=$(echo "tt_lung_diag_${ROW}" | tr '/' '_' | cut -c1-60)
T=$(mktemp)
sed -e "s|__JOB__|$JOB|g" -e "s|__MEM__|24000|g" -e "s|__WALL__|1:00|g" -e "s|__ROW__|$ROW|g" -e "s|__COMMIT__|$COMMIT|g" "$HERE/jobs/diag.bsub" > "$T"
$B put "$T" $R/code/$JOB.bsub > /dev/null
rm -f "$T"
$B ssh "cd $R && bsub < code/$JOB.bsub"
