#!/bin/bash
DS=$1; SMP=$2
export TT_WINDOWS_PER_PARITY=${TT_WINDOWS_PER_PARITY:-10}
cd <work>/code/benchmarks/components
( . <work>/env/activate_torch.sh; python run_detectors.py $DS $SMP otsu_h,adaptive_peak,cellpose_sam,instanseg_brightfield )
( . <work>/env/activate_tf.sh; python run_detectors.py $DS $SMP stardist_he )
( . <work>/env/activate_torch.sh; export PYTHONPATH=$TT/cellpose3:$PYTHONPATH; python run_detectors.py $DS $SMP cellpose_nuclei )
