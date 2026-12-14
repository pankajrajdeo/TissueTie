#!/bin/bash
set -e
NAME=$1; VENV=$2; MEM=$3; WALL=$4; CMD=$5; ARRAY=$6
HERE=$(cd "$(dirname "$0")" && pwd)
JD=${JOBDIR:-$HERE/jobs}
mkdir -p "$JD"
J="ttcmp_$NAME"
OUTSUF=""
if [ -n "$ARRAY" ]; then
  RANGE=${ARRAY%%%*}
  J="ttcmp_${NAME}[$RANGE]"
  case $ARRAY in *%*) J="$J%${ARRAY##*%}";; esac
  OUTSUF=".%I"
fi
{
echo '#!/bin/bash'
echo "#BSUB -J \"$J\""
echo "#BSUB -o <work>/comparators/logs/$NAME.%J$OUTSUF.out"
echo "#BSUB -e <work>/comparators/logs/$NAME.%J$OUTSUF.err"
echo "#BSUB -q normal"
echo "#BSUB -sp 1"
echo "#BSUB -n 8"
echo "#BSUB -M $MEM"
echo "#BSUB -R \"rusage[mem=$MEM] span[hosts=1]\""
echo "#BSUB -W $WALL"
echo '. <work>/comparators/code/env/common.sh'
[ "$VENV" != none ] && echo ". \$TT/venvs/$VENV/bin/activate"
echo 'export OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 MKL_NUM_THREADS=8 NUMEXPR_NUM_THREADS=8 ITK_GLOBAL_DEFAULT_NUMBER_OF_THREADS=8'
echo 'cd <work>/comparators/code'
echo "$CMD"
} > "$JD/$NAME.bsub"
echo "$JD/$NAME.bsub"
