#!/bin/bash
set -e
TOOL=$1; SETTING=$2; SET=$3; WALL=$4; PLANTED=${5:-none}; PAR=${6:-4}; START=${7:-A}
HERE=$(cd "$(dirname "$0")" && pwd)
N=$(wc -l < $HERE/lists/$SET.txt)
case $SET in hdb*) WD=hdb;; zen*) WD=zenpair;; cosmx*) WD=cosmx;; xen*) WD=xen;; lung*) WD=set2;; set1f) WD=set1;; set1*) WD=set1_w2;; set2*) WD=set2;; *) WD=$SET;; esac
case $TOOL in cv_sift|palom|elastix|wsireg|valis|histoalign|histology_align|accredit|pharaoh|vendor|tissuetie) ;; *) echo bad tool; exit 1;; esac
NAME=${TOOL}_${SETTING}_${SET}_${START}_${PLANTED}
CMD="ID=\$(sed -n \${LSB_JOBINDEX}p lists/$SET.txt | sed s#/#__#); python common/runner.py $TOOL \$CMP/work/$WD/\$ID/inputs.json --setting $SETTING --planted $PLANTED --start $START --out \$CMP/work/runs/$SET/$TOOL/$SETTING/$START/$PLANTED/\$ID${SKIP_EXISTING:+ --skip_existing}"
if [ "$SET" = set3 ] || [ "$SET" = set3x ] || [ "$SET" = set3t ]; then
CMD="read WD ID < <(sed -n \${LSB_JOBINDEX}p lists/$SET.txt); python common/runner.py $TOOL \$CMP/work/\$WD/\$ID/inputs.json --setting $SETTING --planted $PLANTED --start $START --out \$CMP/work/runs/$SET/$TOOL/$SETTING/$START/$PLANTED/\$ID${SKIP_EXISTING:+ --skip_existing}"
fi
$HERE/mkjob.sh $NAME torch 32000 $WALL "$CMD" "${INDEXES:-1-$N}%$PAR"
