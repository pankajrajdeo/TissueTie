#!/bin/bash
B=<projects>/LungMAP_Histopathology/deploy/cluster/bmi
HERE=$(cd "$(dirname "$0")" && pwd)
$B ssh 'cd <work>/comparators/work && find runs -name result.json | tar czf ../results_pull.tgz -T -'
rm -rf $HERE/dev/pulled && mkdir -p $HERE/dev/pulled
$B get <work>/comparators/results_pull.tgz $HERE/dev/results_pull.tgz >/dev/null
tar xzf $HERE/dev/results_pull.tgz -C $HERE/dev/pulled
find $HERE/dev/pulled -name result.json | wc -l
