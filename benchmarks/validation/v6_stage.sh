#!/bin/bash
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
B=$ROOT/../LungMAP_Histopathology/deploy/cluster/bmi
V6=<work>/validation/V6
STAGE=${1:?stage}
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/code/lists" "$T/jobs/$STAGE"
cp "$HERE"/v6_lists/*.txt "$T/code/lists/"
cp "$HERE"/v6_prep.py "$HERE"/v6_v1_section.py "$HERE"/v6_v3_run.py "$HERE"/v1_section.py "$HERE"/v3_common.py "$HERE"/v3_placements.py "$HERE"/v3_assignment.py "$T/code/"
[ -f "$HERE/v6_v1_sections.txt" ] && cp "$HERE/v6_v1_sections.txt" "$T/code/"
python3 "$HERE/v6_jobs.py" "$STAGE" "$T/jobs/$STAGE" > "$T/names.txt"
COPYFILE_DISABLE=1 tar -C "$T" -czf "$T/pack.tgz" code jobs
$B ssh "mkdir -p $V6/code $V6/jobs $V6/logs $V6/V1 $V6/V3" > /dev/null
$B put "$T/pack.tgz" $V6/pack.tgz > /dev/null
CMDS="cd $V6 && tar -xzf pack.tgz && rm pack.tgz"
while read N; do
  CMDS="$CMDS; echo \"$STAGE \$(date -u +%FT%TZ) $N \$(bsub < jobs/$STAGE/$N.bsub | tail -n 1)\" | tee -a $V6/submitted.log"
done < "$T/names.txt"
$B ssh "$CMDS"
