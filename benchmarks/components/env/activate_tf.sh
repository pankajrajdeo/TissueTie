. <work>/env/common.sh
source $TT/venvs/tf/bin/activate
for d in $TT/venvs/torch/lib/python3.12/site-packages/nvidia/*/lib; do LD_LIBRARY_PATH=$d${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}; done
export LD_LIBRARY_PATH
