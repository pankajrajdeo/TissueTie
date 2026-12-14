. <work>/env/common.sh
set -e
cd $TT/src
[ -d histoalign ] || git clone https://github.com/murti-abhishek/histoalign.git
[ -d histology_align ] || git clone https://github.com/osamashiraz/histology_align.git
cd histoalign && git log -1 --format='%H %cd' && cat LICENSE | head -5
[ -d $TT/venvs/ha ] || python3 -m venv $TT/venvs/ha
. $TT/venvs/ha/bin/activate
pip install -q --upgrade pip
pip install -q -e $TT/src/histoalign
pip install -q scikit-image scipy numpy pandas pyarrow tifffile openslide-python openslide-bin opencv-python-headless
python -c "import histoalign, SimpleITK; print('histoalign ok', getattr(histoalign,'__version__','?'), SimpleITK.Version_VersionString())"
histoalign --help | head -20
du -sh $TT/venvs/ha
