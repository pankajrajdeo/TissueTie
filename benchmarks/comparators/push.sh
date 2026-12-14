#!/bin/bash
set -e
B=<projects>/LungMAP_Histopathology/deploy/cluster/bmi
HERE=$(cd "$(dirname "$0")" && pwd)
T=$(mktemp -d)
mkdir -p "$T/stage/lung"
cp -R "$HERE/." "$T/stage/"
cp "$HERE/../sets/lung/sections.tsv" "$HERE/../sets/lung/run_section.py" "$T/stage/lung/"
COPYFILE_DISABLE=1 tar --exclude=__pycache__ --exclude='*.pyc' -C "$T/stage" -czf "$T/cmp.tgz" .
$B put "$T/cmp.tgz" <work>/comparators/cmp.tgz
$B ssh 'mkdir -p <work>/comparators/code && cd <work>/comparators/code && tar -xzf ../cmp.tgz && rm ../cmp.tgz'
rm -rf "$T"
