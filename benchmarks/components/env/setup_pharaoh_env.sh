. <work>/env/common.sh
set -e
[ -d $TT/venvs/pharaoh ] || python3 -m venv $TT/venvs/pharaoh
. $TT/venvs/pharaoh/bin/activate
pip install -q numpy==2.2.6 pandas scipy matplotlib pillow opencv-python-headless tifffile imagecodecs ome-types "pyvips[binary]" shapely scikit-image scikit-learn tqdm psutil zarr pyarrow PyQt5 2>&1 | tail -5
python -c "import cv2, pyvips, tifffile; print('pharaoh deps ok', cv2.__version__, pyvips.__version__)"
du -sh $TT/venvs/pharaoh
sed -n 1,80p $TT/src/PHARAOH/version_5.0_macos_linux/run_pharaoh_cli.sh
