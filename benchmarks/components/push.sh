#!/bin/bash
set -e
B=<projects>/LungMAP_Histopathology/deploy/cluster/bmi
HERE=$(cd "$(dirname "$0")" && pwd)
T=$(mktemp -d)
tar --exclude=__pycache__ --exclude='*.pyc' -C "$HERE" -czf "$T/components.tgz" .
$B put "$T/components.tgz" <work>/components.tgz
$B ssh 'mkdir -p <work>/code/benchmarks/components && cd <work>/code/benchmarks/components && tar -xzf <work>/components.tgz && rm <work>/components.tgz'
rm -rf "$T"
