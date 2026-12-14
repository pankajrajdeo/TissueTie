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
export OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 MKL_NUM_THREADS=8 NUMEXPR_NUM_THREADS=8 ITK_GLOBAL_DEFAULT_NUMBER_OF_THREADS=8
export PYTHONDONTWRITEBYTECODE=1
cd $V/code
H
}

push() {
  mkdir -p "$TMP/code"
  cp "$HERE"/v4_*.py "$HERE"/v5_*.py "$TMP/code/" 2>/dev/null || cp "$HERE"/v4_*.py "$TMP/code/"
  COPYFILE_DISABLE=1 tar -C "$TMP/code" -czf "$TMP/code.tgz" .
  $B ssh "mkdir -p $V/code $V/logs $V/out"
  $B put "$TMP/code.tgz" $V/code.tgz > /dev/null
  $B ssh "cd $V/code && tar -xzf ../code.tgz && rm ../code.tgz"
}

case ${1:-} in
  push) push;;
  shim)
    $B ssh "S=<work>/venvs/cmp_wsireg/lib/python3.12/site-packages; mkdir -p $V/itk_shim && cd $V/itk_shim && for f in \$S/itk \$S/itkConfig.py \$S/itk_*.libs; do ln -sfn \$f .; done; ls";;
  stored)
    push
    { header stored 1:00; echo "<work>/venvs/tt_pkg_936bc65f/bin/python v4_stored.py $V/stored.json"; } > "$TMP/stored.bsub"
    $B put "$TMP/stored.bsub" $V/stored.bsub > /dev/null
    $B ssh "cd $V && bsub < stored.bsub";;
  harness)
    push
    : > "$TMP/tasks.txt"
    for s in as_shipped rotate30 flip scale1.1 crop70; do
      for c in brain_gbm breast_5k cervix_5k crc_io heart liver_cancer ovary_5k prostate_5k tonsil_flh tonsil_rfh; do echo "$s $c" >> "$TMP/tasks.txt"; done
    done
    $B put "$TMP/tasks.txt" $V/tasks.txt > /dev/null
    { header harness 4:00 "1-50%4"; echo 'read K S < <(sed -n ${LSB_JOBINDEX}p '$V'/tasks.txt); <work>/venvs/tt_pkg_936bc65f/bin/python v4_harness.py $K $S'; } > "$TMP/harness.bsub"
    $B put "$TMP/harness.bsub" $V/harness.bsub > /dev/null
    $B ssh "cd $V && bsub < harness.bsub";;
  *) echo "usage: v4_submit.sh push|shim|stored|harness"; exit 2;;
esac
