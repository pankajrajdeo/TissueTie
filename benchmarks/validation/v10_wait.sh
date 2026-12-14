#!/bin/bash
HERE=$(cd "$(dirname "$0")" && pwd)
B=$HERE/../../../LungMAP_Histopathology/deploy/cluster/bmi
PATTERN=${1:-ttval_v10}
while :; do
  N=$($B ssh "bjobs -w 2>/dev/null | grep $PATTERN | grep -cE ' (PEND|RUN|PSUSP|USUSP|SSUSP|UNKWN) '" 2>/dev/null | grep -oE '^[0-9]+' | head -1)
  [ "${N:-1}" = "0" ] && break
  sleep 300
done
echo "no $PATTERN job is left in the queue"
