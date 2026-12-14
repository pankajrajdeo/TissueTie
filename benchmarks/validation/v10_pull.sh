#!/bin/bash
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
B=$ROOT/../LungMAP_Histopathology/deploy/cluster/bmi
V10=<work>/validation/V10
DEST=${1:?destination folder}
mkdir -p "$DEST"
$B ssh "cd $V10 && tar czf pull.tgz out out_grid1e6 submitted.log 2>/dev/null || true" > /dev/null
$B get $V10/pull.tgz "$DEST/pull.tgz" > /dev/null
tar -xzf "$DEST/pull.tgz" -C "$DEST" 2>/dev/null
$B ssh "rm -f $V10/pull.tgz" > /dev/null
echo "pulled to $DEST"
