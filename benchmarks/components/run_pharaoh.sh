#!/bin/bash
DS=$1; SMP=$2
TT=<work>
cd $TT/code/benchmarks/components
( . $TT/env/activate_torch.sh; python prep_pharaoh.py $DS $SMP ) || exit 1
IN=$TT/work/$DS/$SMP/pharaoh_in
OUT=$TT/work/$DS/$SMP/pharaoh_out
rm -rf $OUT
. $TT/env/common.sh
. $TT/venvs/pharaoh/bin/activate
export QT_QPA_PLATFORM=offscreen
START=$(date +%s)
python $TT/src/PHARAOH/version_5.0_macos_linux/run_pharaoh.py --moving $IN/dapi.ome.tif --fixed $IN/he.ome.tif --run-dir $OUT --monitor > $TT/work/$DS/$SMP/pharaoh_stdout.txt 2>&1
echo "rc $? seconds $(( $(date +%s) - START ))" | tee $TT/work/$DS/$SMP/pharaoh_rc.txt
rm -f $IN/*.tif
