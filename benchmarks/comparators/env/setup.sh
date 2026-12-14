. <work>/comparators/code/env/common.sh
set -x
TOOL=$1
V=$TT/venvs/cmp_$TOOL
S=$CMP/src
mkdir -p $S
if [ "$TOOL" = palom ]; then
  export CONDA_PKGS_DIRS=$CMP/pkgs; [ -d $V ] || conda create -y -q --override-channels -c conda-forge -p $V python=3.10 pip
  export PATH=$V/bin:$PATH
else
  [ -d $V ] || python3 -m venv $V
  . $V/bin/activate
fi
pip install -q --upgrade pip
clone() { [ -d $S/$2 ] || git clone --depth 1 $1 $S/$2; (cd $S/$2; git log -1 --format='%H %cd'; ls | head -30; for f in LICENSE LICENSE.txt LICENSE.md COPYING; do [ -f $f ] && { echo "== $f"; head -12 $f; }; done); }
case $TOOL in
  cv) pip install -q numpy opencv-contrib-python-headless scikit-image scipy pandas tifffile imagecodecs pyarrow;;
  palom) pip install -q palom numpy opencv-python-headless tifffile imagecodecs; pip show palom | head -12;;
  wsireg) pip install -q wsireg itk-elastix numpy opencv-python-headless tifffile imagecodecs 'zarr<3'; pip show wsireg itk-elastix | grep -E "Name|Version|License";;
  valis) pip install -q torch torchvision --index-url https://download.pytorch.org/whl/cpu; pip install -q valis-wsi pyvips-binary imagecodecs; pip show valis-wsi | head -12;;
  accredit) clone https://github.com/LeeZhou-bearway/ACCREDIT.git ACCREDIT; pip install -q numpy opencv-python-headless scikit-image scipy pandas tifffile imagecodecs SimpleITK shapely matplotlib; cat $S/ACCREDIT/requirements*.txt 2>/dev/null | head -40;;
  hista) clone https://github.com/osamashiraz/histology_align.git histology_align; pip install -q -e $S/histology_align 2>&1 | tail -5;;
  pharaoh) clone https://github.com/yaosicong1999/PHARAOH.git PHARAOH; pip install -q numpy==2.2.6 pandas scipy matplotlib pillow opencv-python-headless tifffile imagecodecs ome-types "pyvips[binary]" shapely scikit-image scikit-learn tqdm psutil zarr pyarrow PyQt5;;
esac
pip freeze > $V/freeze.txt
du -sh $V
