. <work>/env/common.sh
KEYS='^(torch|torchvision|numpy|scipy|pandas|scikit-image|opencv-python-headless|tifffile|openslide-python|openslide-bin|imagecodecs|kornia|timm|transformers|huggingface[-_]hub|matplotlib|pillow|cellpose|instanseg-torch|lightglue|romatch|gdown|tensorflow|keras|stardist|csbdeep|nvidia-cuda-nvcc-cu12|segmentation[-_]models[-_]pytorch|zarr|numcodecs|numba|llvmlite)(==| @ )'
echo "# torch venv"
$TT/venvs/torch/bin/python --version
$TT/venvs/torch/bin/pip freeze 2>/dev/null | grep -i -E "$KEYS"
echo "# tf venv"
$TT/venvs/tf/bin/python --version
$TT/venvs/tf/bin/pip freeze 2>/dev/null | grep -i -E "$KEYS"
echo "# cellpose3 target"
ls $TT/cellpose3 | grep dist-info
echo "# hover_pkgs target"
ls $TT/hover_pkgs | grep dist-info
echo "# cloned repositories"
for d in $TT/src/*; do (cd $d && echo "$(basename $d) $(git rev-parse HEAD) $(git remote get-url origin)"); done
echo "# lightglue"
$TT/venvs/torch/bin/pip freeze 2>/dev/null | grep -i lightglue
echo "# sizes"
du -sh $TT/venvs/torch $TT/venvs/tf $TT/cellpose3 $TT/hover_pkgs $TT/src $TT/cache $TT
