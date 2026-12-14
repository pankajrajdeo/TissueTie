set -uo pipefail
TT=<work>
. $TT/env/activate_tf.sh
python $TT/env/smoke_stardist.py
. $TT/env/activate_torch.sh
cd $TT/env
for s in lightglue loftr roma xfeat superglue dinov2 cellpose instanseg; do python smoke_$s.py; done
PYTHONPATH=$TT/cellpose3 python smoke_cellpose_nuclei.py
for s in hovernet hovernext; do python smoke_$s.py; done
