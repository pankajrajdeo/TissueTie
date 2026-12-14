#!/bin/bash
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
CMD=${1:-}
export V23_SOURCE=1
. "$HERE/v2_run.sh"
case $CMD in
  assign)
    push
    job assign v3_sections.txt 40000 3:00 'python v3_assignment.py --section $ID' 4
    ;;
  bins)
    push
    job bins v3_hd_sections.txt 48000 4:00 'python v3_bins.py --section $ID' 4
    ;;
  *) echo "usage: v3_run.sh assign|bins"; exit 2;;
esac
