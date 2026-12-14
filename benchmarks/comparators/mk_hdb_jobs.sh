#!/bin/bash
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
SET=$1
while read TOOL SETTING WALL PAR START; do
  "$HERE/mkrun.sh" $TOOL $SETTING $SET $WALL none $PAR $START > /dev/null
done < "$HERE/hdb_specs.txt"
ls "$HERE/jobs" | grep "_${SET}_" | sed 's/.bsub$//'
