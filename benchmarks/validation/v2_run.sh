#!/bin/bash
set -eu
shopt -s nullglob
HERE=$(cd "$(dirname "$0")" && pwd)
B=<projects>/LungMAP_Histopathology/deploy/cluster/bmi
V=<work>/validation/V23
CMD=${1:-}
N=${2:-}

push() {
  $B ssh "mkdir -p $V/code $V/logs $V/jobs $V/nuclei $V/placed $V/out_v2 $V/out_v3 $V/out_bins"
  for f in "$HERE"/v2_*.py "$HERE"/v3_*.py "$HERE"/v2_sections.txt "$HERE"/v3_sections.txt "$HERE"/v3_hd_sections.txt; do
    $B put "$f" "$V/code/$(basename "$f")" > /dev/null
  done
}

job() {
  local NAME=$1 LIST=$2 MEM=$3 WALL=$4 BODY=$5 NCPU=${6:-4}
  local COUNT
  COUNT=$(wc -l < "$HERE/$LIST")
  $B ssh "cat > $V/jobs/$NAME.bsub <<'EOF2'
#!/bin/bash
#BSUB -J \"ttval_v23_$NAME[1-$COUNT]%8\"
#BSUB -o $V/logs/$NAME.%J.%I.out
#BSUB -e $V/logs/$NAME.%J.%I.err
#BSUB -q normal
#BSUB -n $NCPU
#BSUB -M $MEM
#BSUB -R \"rusage[mem=$MEM] span[hosts=1]\"
#BSUB -W $WALL
. <work>/comparators/code/env/common.sh
. \$TT/venvs/tt_pkg_936bc65f/bin/activate
export OMP_NUM_THREADS=$NCPU OPENBLAS_NUM_THREADS=$NCPU MKL_NUM_THREADS=$NCPU NUMEXPR_NUM_THREADS=$NCPU
cd $V/code
ID=\$(sed -n \${LSB_JOBINDEX}p $LIST)
$BODY
EOF2
cd $V && bsub < jobs/$NAME.bsub"
}

[ "${V23_SOURCE:-}" = 1 ] && return 0
case $CMD in
  push) push;;
  prep)
    push
    job prep v3_sections.txt 24000 1:00 'INP=$(python -c "import v3_common as C,sys; print(C.inputs_path(sys.argv[1]))" $ID); python $CMP/code/common/nuclei_export.py --inputs $INP --out $TT/validation/V23/nuclei/$ID.npy && python v3_placements.py --section $ID'
    ;;
  controls)
    push
    job controls v2_sections.txt 16000 3:00 'python v2_controls.py --section $ID'
    ;;
  *) echo "usage: v2_run.sh push|prep|controls"; exit 2;;
esac
