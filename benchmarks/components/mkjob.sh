#!/bin/bash
set -e
NAME=$1; ENVN=$2; QUEUE=$3; MEM=$4; WALL=$5; CMD=$6; ARRAY=$7
HERE=$(cd "$(dirname "$0")" && pwd)
J="tt_models_$NAME"
if [ -n "$ARRAY" ]; then
  RANGE=${ARRAY%%%*}
  J="tt_models_${NAME}[$RANGE]"
  case $ARRAY in *%*) J="$J%${ARRAY##*%}";; esac
fi
OUTSUF=""
[ -n "$ARRAY" ] && OUTSUF=".%I"
{
echo '#!/bin/bash'
echo "#BSUB -J \"$J\""
echo "#BSUB -o <work>/logs/$NAME.%J$OUTSUF.out"
echo "#BSUB -e <work>/logs/$NAME.%J$OUTSUF.err"
echo "#BSUB -q $QUEUE"
if [ "$QUEUE" != normal ]; then echo '#BSUB -gpu "num=1:gmem=20G"'; fi
echo "#BSUB -n 4"
echo "#BSUB -M $MEM"
echo "#BSUB -R \"rusage[mem=$MEM] span[hosts=1]\""
echo "#BSUB -W $WALL"
case $ENVN in
  torch) echo '. <work>/env/activate_torch.sh';;
  tf) echo '. <work>/env/activate_tf.sh';;
  cp3) echo '. <work>/env/activate_torch.sh'; echo 'export PYTHONPATH=$TT/cellpose3:$PYTHONPATH';;
  ha) echo '. <work>/env/common.sh'; echo '. $TT/venvs/ha/bin/activate';;
esac
echo 'cd <work>/code/benchmarks/components'
echo "$CMD"
} > "$HERE/jobs/$NAME.bsub"
echo "$HERE/jobs/$NAME.bsub"
