#!/bin/bash
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
B=$ROOT/../LungMAP_Histopathology/deploy/cluster/bmi
V7=<work>/validation/V7
STAGE=${1:?stage}
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/code" "$T/jobs"
cp "$HERE"/v7_section.py "$HERE"/v7_histoalign_check.py "$HERE"/v7_self_check.py "$HERE"/v1_section.py "$HERE"/v6_settings.tsv "$T/code/"
python3 "$HERE/v7_jobs.py" sections untouched > "$T/code/sections_untouched.tsv"
python3 "$HERE/v7_jobs.py" sections development > "$T/code/sections_development.tsv"
python3 "$HERE/v7_jobs.py" "$STAGE" "$T/jobs" > "$T/names.txt"
COPYFILE_DISABLE=1 tar -C "$T" -czf "$T/pack.tgz" code jobs
$B ssh "mkdir -p $V7/code $V7/jobs $V7/logs $V7/work" > /dev/null
$B put "$T/pack.tgz" $V7/pack.tgz > /dev/null
CMDS="cd $V7 && tar -xzf pack.tgz && rm pack.tgz"
while read N; do
  CMDS="$CMDS; echo \"$STAGE \$(date -u +%FT%TZ) $N \$(bsub < jobs/$N.bsub | tail -n 1)\" | tee -a $V7/submitted.log"
done < "$T/names.txt"
$B ssh "$CMDS"
