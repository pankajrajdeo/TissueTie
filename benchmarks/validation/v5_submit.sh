#!/bin/bash
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
B=<projects>/LungMAP_Histopathology/deploy/cluster/bmi
V=<work>/validation/V45
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

header() {
  local name=$1 wall=$2 array=${3:-}
  local j="ttval_v45_$name" out=".%J"
  if [ -n "$array" ]; then j="ttval_v45_${name}[${array%%%*}]%${array##*%}"; out=".%J.%I"; fi
  cat <<H
#!/bin/bash
#BSUB -J "$j"
#BSUB -o $V/logs/$name$out.out
#BSUB -e $V/logs/$name$out.err
#BSUB -q normal
#BSUB -sp 1
#BSUB -n 8
#BSUB -M 32000
#BSUB -R "rusage[mem=32000] span[hosts=1]"
#BSUB -W $wall
. <work>/comparators/code/env/common.sh
. <work>/venvs/torch/bin/activate
export OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 MKL_NUM_THREADS=8 NUMEXPR_NUM_THREADS=8 ITK_GLOBAL_DEFAULT_NUMBER_OF_THREADS=8
export PYTHONDONTWRITEBYTECODE=1
cd $V/code
H
}

case ${1:-} in
  prep)
    "$HERE/v4_submit.sh" push > /dev/null 2>&1
    { header v5prep 0:30; echo "python v5_prep.py"; } > "$TMP/prep.bsub"
    $B put "$TMP/prep.bsub" $V/v5prep.bsub > /dev/null
    $B ssh "cd $V && bsub < v5prep.bsub";;
  run)
    : > "$TMP/v5tasks.txt"
    for tool in wsireg elastix valis; do
      for setting in default recommended; do
        for p in rot30 scale1.1 none; do echo "$tool $setting $p" >> "$TMP/v5tasks.txt"; done
      done
    done
    $B put "$TMP/v5tasks.txt" $V/v5tasks.txt > /dev/null
    CMD='read T S P < <(sed -n ${LSB_JOBINDEX}p '$V'/v5tasks.txt); python <work>/comparators/code/common/runner.py $T '$V'/v5/inputs/heart/inputs.json --setting $S --planted $P --start A --out '$V'/v5/runs/$T/$S/$P/heart --skip_existing'
    { header v5run 3:00 "1-18%3"; echo "$CMD"; } > "$TMP/v5run.bsub"
    $B put "$TMP/v5run.bsub" $V/v5run.bsub > /dev/null
    $B ssh "cd $V && bsub < v5run.bsub";;
  *) echo "usage: v5_submit.sh prep|run"; exit 2;;
esac
