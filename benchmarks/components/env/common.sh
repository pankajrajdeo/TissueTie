export TT=<work>
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy
export LC_ALL=C PYTHONNOUSERSITE=1 MPLBACKEND=Agg PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
export TMPDIR=$TT/tmp
mkdir -p $TMPDIR
export TORCH_HOME=$TT/cache/torch
export HF_HOME=$TT/cache/hf
export XDG_CACHE_HOME=$TT/cache/xdg
export CELLPOSE_LOCAL_MODELS_PATH=$TT/cache/cellpose
export INSTANSEG_BIOIMAGEIO_PATH=$TT/cache/instanseg
export KERAS_HOME=$TT/cache/keras
export STARDIST_CACHE=$TT/cache/stardist
export KORNIA_HOME=$TT/cache/kornia
