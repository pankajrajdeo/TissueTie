#!/bin/bash
set -e
B=<projects>/LungMAP_Histopathology/deploy/cluster/bmi
HERE=$(cd "$(dirname "$0")" && pwd)
R=<work>/lung_proof
T=$(mktemp -d)
tar --exclude=__pycache__ --exclude='*.pyc' -C "$HERE" -czf "$T/lung.tgz" .
$B put "$T/lung.tgz" $R/lung.tgz
$B ssh "mkdir -p $R/code/lung && cd $R/code/lung && tar -xzf $R/lung.tgz && rm $R/lung.tgz"
rm -rf "$T"
