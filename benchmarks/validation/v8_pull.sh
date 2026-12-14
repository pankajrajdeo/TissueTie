#!/bin/bash
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
B=$ROOT/../LungMAP_Histopathology/deploy/cluster/bmi
V8=<work>/validation/V8
DEST=${1:?destination folder}
SUB=${2:-out}
mkdir -p "$DEST"
$B ssh "cd $V8 && rm -f out.tgz && tar -czf out.tgz $SUB" > /dev/null
$B get $V8/out.tgz "$DEST/out.tgz" > /dev/null
tar -xzf "$DEST/out.tgz" -C "$DEST"
rm -f "$DEST/out.tgz"
echo "pulled to $DEST/$SUB"
