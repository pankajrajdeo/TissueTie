. <work>/env/common.sh
. $TT/venvs/tf/bin/activate
pip install -q openslide-python openslide-bin pandas pyarrow 2>&1 | tail -3
python -c "import openslide, pandas; print('ok', openslide.__version__)"
