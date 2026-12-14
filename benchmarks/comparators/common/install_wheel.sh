#!/bin/bash
S8=$1; SHA=$2; WNAME=$3
. <work>/comparators/code/env/common.sh
W=$CMP/wheel_$S8
F=$W/$WNAME
echo "$SHA  $F" | sha256sum -c - || exit 1
V=$TT/venvs/tt_pkg_$S8
if [ -x $V/bin/tissuetie ]; then
  rm -rf $W/unpacked; mkdir -p $W/unpacked
  python3 -c "import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" $F $W/unpacked
  SP=$($V/bin/python -c "import os, tissuetie; print(os.path.dirname(tissuetie.__file__))") || exit 1
  diff -r -q -x __pycache__ $W/unpacked/tissuetie $SP || { echo "the installed package differs from the wheel"; exit 1; }
  rm -rf $W/unpacked
  METHOD="environment installed beforehand by the measurement agent with --no-deps from copied dependencies; every file of the installed package was compared with the wheel and none differs"
else
  python3 -m venv $V
  . $V/bin/activate
  pip install -q --upgrade pip
  pip install -q $F h5py
  METHOD="installed from the wheel with pip from the package index"
fi
$V/bin/pip freeze > $W/freeze.txt
SRC=$TT/calibration/wheels/wheel_$S8
[ -f $SRC/PROVENANCE.txt ] && cp $SRC/PROVENANCE.txt $W/PROVENANCE.txt
printf 'frozen wheel %s (SHA-256 %s); %s' "$S8" "$SHA" "$METHOD" > $W/FROZEN.txt
$V/bin/tissuetie --version
