#!/bin/zsh
# The corrected measurement on LungChat's 44 stored sections (store untouched), then the planted tests on the frames it wrote.
# Run from anywhere: LUNGCHAT=<LungChat checkout> TISSUETIE=<this checkout> OUT=<folder> zsh dry_run_44.sh
cd $LUNGCHAT
export PYTHONFAULTHANDLER=1 LUNGCHAT_DATA_ROOT=$PWD/.build-data/data_root LUNGCHAT_DEPLOYMENT=lungmap PYTHONPATH=src:src/api:$TISSUETIE/src
PY=.build-data/venv/bin/python
for f in .build-data/scratch_align/after_measurement_fix/*/*.json; do
  layer=$(basename $(dirname $f)); sid=$(basename $f .json)
  [ -f $OUT/$layer/$sid.json ] && continue
  $PY -c "
from lungchat.ingest.histology.command import _description
from lungchat.ingest.histology.align_command import align_sections
from pathlib import Path
d=_description('LungMAP')
align_sections(d, sections=['$sid'], layers=['$layer'], out=Path('$OUT'), log=print)
" >> $OUT.log 2>&1 || echo "FAILED $layer/$sid" >> $OUT.log
done
C=$TISSUETIE/benchmarks/calibration
$PY $C/real_sections.py --out $OUT.planted_real --workers 2 --frames $PWD/$OUT > $OUT.planted_real.log 2>&1
$PY $C/coverage_rules.py --out $OUT.planted_cov --workers 2 --frames $PWD/$OUT > $OUT.planted_cov.log 2>&1
echo all-done >> $OUT.log
