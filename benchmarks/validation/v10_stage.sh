#!/bin/bash
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
B=$ROOT/../LungMAP_Histopathology/deploy/cluster/bmi
V10=<work>/validation/V10
STAGE=${1:?stage}
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/code" "$T/jobs"
cp "$HERE"/v10_section.py "$HERE"/v10_expression.tsv "$T/code/"
python3 "$HERE/v10_jobs.py" sections all > "$T/code/sections_all.tsv"
python3 "$HERE/v10_jobs.py" sections targets > "$T/code/sections_targets.tsv"
python3 "$HERE/v10_jobs.py" sections notargets > "$T/code/sections_notargets.tsv"
python3 "$HERE/v10_jobs.py" "$STAGE" "$T/jobs" > "$T/names.txt"
COPYFILE_DISABLE=1 tar -C "$T" -czf "$T/pack.tgz" code jobs
$B ssh "mkdir -p $V10/code $V10/jobs $V10/logs $V10/work" > /dev/null
$B put "$T/pack.tgz" $V10/pack.tgz > /dev/null
CMDS="cd $V10 && tar -xzf pack.tgz && rm pack.tgz"
while read N; do
  CMDS="$CMDS; echo \"$STAGE \$(date -u +%FT%TZ) $N \$(bsub < jobs/$N.bsub | tail -n 1)\" | tee -a $V10/submitted.log"
done < "$T/names.txt"
$B ssh "$CMDS"
