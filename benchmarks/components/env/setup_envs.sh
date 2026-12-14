set -euo pipefail
TT=<work>
HERE=$(cd "$(dirname "$0")" && pwd)

mkdir -p $TT/{env,jobs,logs,venvs,src,cache,tmp}
cp $HERE/*.sh $HERE/*.py $TT/env/

. $TT/env/common.sh

python3 -m venv $TT/venvs/torch
source $TT/venvs/torch/bin/activate
pip install --upgrade pip wheel setuptools
pip install torch==2.14.1 torchvision==0.29.1 --index-url https://download.pytorch.org/whl/cu126
pip install numpy scipy pandas scikit-image opencv-python-headless tifffile openslide-python openslide-bin imagecodecs kornia timm transformers huggingface_hub matplotlib pillow
printf 'torch==2.14.1\ntorchvision==0.29.1\n' > $TMPDIR/constraints.txt
pip install -c $TMPDIR/constraints.txt cellpose==4.2.1.1
pip install -c $TMPDIR/constraints.txt instanseg-torch==0.1.2
pip install -c $TMPDIR/constraints.txt romatch==0.1.2
pip install -c $TMPDIR/constraints.txt gdown
pip install -c $TMPDIR/constraints.txt "git+https://github.com/cvg/LightGlue.git@5a650c444718caffc2669dc0094cde908f42dd73"
pip uninstall -y opencv-python opencv-python-headless
pip install -c $TMPDIR/constraints.txt opencv-python-headless
deactivate

git clone https://github.com/verlab/accelerated_features $TT/src/accelerated_features
git -C $TT/src/accelerated_features checkout e92685f57f8318b18725c5c8c0bd28c7fe188d9a
git clone https://github.com/magicleap/SuperGluePretrainedNetwork $TT/src/SuperGluePretrainedNetwork
git -C $TT/src/SuperGluePretrainedNetwork checkout ddcf11f42e7e0732a0c4607648f9448ea8d73590
git clone https://github.com/vqdang/hover_net $TT/src/hover_net
git -C $TT/src/hover_net checkout 67e2ce5e3f1a64a2ece77ad1c24233653a9e0901
git clone https://github.com/digitalpathologybern/hover_next_inference $TT/src/hover_next_inference
git -C $TT/src/hover_next_inference checkout bde3c9d96172d16513e292d0a2dfcd7ff80202ff

source $TT/venvs/torch/bin/activate
pip install --no-deps --target $TT/cellpose3 "cellpose==3.1.1.3" numba llvmlite
pip install --no-deps --target $TT/hover_pkgs "zarr<3" "numcodecs<0.16" asciitree fasteners geojson shapely toml docopt termcolor tensorboardX psutil deprecated wrapt validators xmltodict pylibCZIrw imgaug
pip install --no-deps --upgrade --target $TT/hover_pkgs "segmentation-models-pytorch==0.3.4" pretrainedmodels efficientnet-pytorch munch six
deactivate

python3 -m venv $TT/venvs/tf
source $TT/venvs/tf/bin/activate
pip install --upgrade pip wheel setuptools
pip install tensorflow==2.22.0 stardist==0.9.2 csbdeep==0.8.2 opencv-python-headless tifffile scikit-image scipy matplotlib nvidia-cuda-nvcc-cu12
deactivate

mkdir -p $TT/cache/hover_net $TT/cache/hover_next
bash $TT/env/download_hover_weights.sh
