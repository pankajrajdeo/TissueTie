#!/bin/bash
cd <work>/code/benchmarks/components
. <work>/env/activate_torch.sh
for m in "$@"; do
  python run_planted.py $m ${TT_SETS:-GSE250346,GSE297945,S-BSST1410,Zenodo-14620362}
done
