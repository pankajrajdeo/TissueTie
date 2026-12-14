#!/bin/bash
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
B=$ROOT/../LungMAP_Histopathology/deploy/cluster/bmi
V11=<work>/validation/V11
STAGE=${1:?stage}
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/code" "$T/jobs/$STAGE"
cp "$HERE"/v11_section.py "$HERE"/v1_section.py "$HERE"/v6_v1_sections.txt "$T/code/"
python3 "$HERE/v11_jobs.py" "$STAGE" "$T/jobs/$STAGE" > "$T/names.txt"
COPYFILE_DISABLE=1 tar -C "$T" -czf "$T/pack.tgz" code jobs
$B ssh "mkdir -p $V11/code $V11/jobs $V11/logs $V11/work" > /dev/null
$B put "$T/pack.tgz" $V11/pack.tgz > /dev/null
CMDS="cd $V11 && tar -xzf pack.tgz && rm pack.tgz"
while read N; do
  CMDS="$CMDS; echo \"$STAGE \$(date -u +%FT%TZ) $N \$(bsub < jobs/$STAGE/$N.bsub | tail -n 1)\" | tee -a $V11/submitted.log"
done < "$T/names.txt"
$B ssh "$CMDS"
