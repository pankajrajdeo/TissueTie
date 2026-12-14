#!/bin/bash
# submits every row of sections.tsv that is not in the done list, at most MAXJOBS tt_lung_ jobs queued or running
B=<projects>/LungMAP_Histopathology/deploy/cluster/bmi
HERE=$(cd "$(dirname "$0")" && pwd)
LIST=$1; MAXJOBS=${2:-10}
while read -r ROW VARIANT FLAGS; do
  [ -z "$ROW" ] && continue
  while true; do
    n=$($B ssh 'bjobs -w 2>/dev/null | grep -c "tt_lung_.*"' | tr -d '\r' | grep -E '^[0-9]+$' | tail -1)
    [ -n "$n" ] && [ "$n" -lt "$MAXJOBS" ] && break
    sleep 30
  done
  "$HERE/submit.sh" "$ROW" "$VARIANT" "$FLAGS" | grep -o "Job <[0-9]*>" | sed "s|^|$ROW $VARIANT |"
done < "$LIST"
echo submitted-all
