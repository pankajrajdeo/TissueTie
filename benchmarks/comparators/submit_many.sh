#!/bin/bash
B=<projects>/LungMAP_Histopathology/deploy/cluster/bmi
D=${JOBSUB:-jobs}
CMDS="cd <work>/comparators"
for n in "$@"; do CMDS="$CMDS; bsub < code/$D/$n.bsub | tail -n 1"; done
$B ssh "$CMDS"
