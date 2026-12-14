#!/bin/bash
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
B=$ROOT/../LungMAP_Histopathology/deploy/cluster/bmi
V8=<work>/validation/V8
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/code"
MODE=${1:-full}
case "$MODE" in
  full) BSUB=v8_extract.bsub; CLEAN="rm -rf out";;
  mappings) BSUB=v8_mappings.bsub; CLEAN="rm -rf out_mappings";;
  *) echo "mode is full or mappings"; exit 2;;
esac
cp "$HERE"/v8_geom.py "$HERE"/v8_fields.py "$HERE"/v8_affine.py "$HERE"/v8_extract.py "$HERE"/v8_extract.bsub "$HERE"/v8_mappings.bsub "$T/code/"
COPYFILE_DISABLE=1 tar -C "$T" -czf "$T/pack.tgz" code
$B ssh "mkdir -p $V8/code $V8/logs" > /dev/null
$B put "$T/pack.tgz" $V8/pack.tgz > /dev/null
$B ssh "cd $V8 && tar -xzf pack.tgz && rm pack.tgz && $CLEAN && echo \"$MODE \$(date -u +%FT%TZ) \$(bsub < code/$BSUB | tail -n 1)\" | tee -a $V8/submitted.log"
