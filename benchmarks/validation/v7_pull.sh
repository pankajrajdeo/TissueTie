#!/bin/bash
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
B=$ROOT/../LungMAP_Histopathology/deploy/cluster/bmi
V7=<work>/validation/V7
DEST=${1:?destination folder}
mkdir -p "$DEST"
$B ssh "cd $V7 && tar czf pull.tgz out_untouched out_development out_b2 out_b2_self submitted.log 2>/dev/null || true" > /dev/null
$B get $V7/pull.tgz "$DEST/pull.tgz" > /dev/null
tar -xzf "$DEST/pull.tgz" -C "$DEST" 2>/dev/null
echo "pulled to $DEST"
