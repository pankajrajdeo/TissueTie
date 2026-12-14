#!/bin/bash
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
B=$ROOT/../LungMAP_Histopathology/deploy/cluster/bmi
V11=<work>/validation/V11
DEST=${1:?destination folder}
mkdir -p "$DEST"
$B ssh "cd $V11 && tar czf pull.tgz out submitted.log 2>/dev/null || true" > /dev/null
$B get $V11/pull.tgz "$DEST/pull.tgz" > /dev/null
tar -xzf "$DEST/pull.tgz" -C "$DEST" 2>/dev/null
echo "pulled to $DEST"
