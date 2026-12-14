#!/bin/bash
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
B=$ROOT/../LungMAP_Histopathology/deploy/cluster/bmi
V9=<work>/validation/V9
STAGE=${1:?stage}
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/code/lists" "$T/jobs/$STAGE"
cp "$HERE"/v9_lists/*.txt "$T/code/lists/"
cp "$HERE"/v9_extended.py "$HERE"/v9_prep.py "$T/code/"
python3 "$HERE/v9_jobs.py" "$STAGE" "$T/jobs/$STAGE" > "$T/names.txt"
COPYFILE_DISABLE=1 tar -C "$T" -czf "$T/pack.tgz" code jobs
$B ssh "mkdir -p $V9/code $V9/jobs $V9/logs" > /dev/null
$B put "$T/pack.tgz" $V9/pack.tgz > /dev/null
CMDS="cd $V9 && tar -xzf pack.tgz && rm pack.tgz"
while read N; do
  CMDS="$CMDS; echo \"$STAGE \$(date -u +%FT%TZ) $N \$(bsub < jobs/$STAGE/$N.bsub | tail -n 1)\" | tee -a $V9/submitted.log"
done < "$T/names.txt"
$B ssh "$CMDS"
