#!/bin/bash
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
B=$ROOT/../LungMAP_Histopathology/deploy/cluster/bmi
V6=<work>/validation/V6
CMP=<work>/comparators
DEST=${1:?destination folder}
mkdir -p "$DEST"
$B ssh "cd $CMP/work && { find runs/v6x runs/v6t runs/v6h -name result.json; find runs/v6x/tissuetie runs/v6t/tissuetie runs/v6h/tissuetie -name transform.json 2>/dev/null; } | tar czf $V6/pull_runs.tgz -T -" > /dev/null
$B ssh "cd $CMP/work/indep_final && ls | grep -E \"^($(paste -sd'|' "$HERE/v6_lists/xenv6.txt"))_(indep.json|windows.tsv)\$\" | tar czf $V6/pull_indep.tgz -T -" > /dev/null
$B ssh "cd $V6 && tar czf pull_other.tgz V1/out V3/out_v3 perpiece_flip.json perpiece_warp.json submitted.log 2>/dev/null || true" > /dev/null
for n in runs indep other; do
  $B get $V6/pull_$n.tgz "$DEST/pull_$n.tgz" > /dev/null
  mkdir -p "$DEST/$n"
  tar -xzf "$DEST/pull_$n.tgz" -C "$DEST/$n" 2>/dev/null
done
echo "pulled to $DEST"
