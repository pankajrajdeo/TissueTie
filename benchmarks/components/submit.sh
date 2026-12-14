#!/bin/bash
B=<projects>/LungMAP_Histopathology/deploy/cluster/bmi
$B ssh "cd <work> && bsub < code/benchmarks/components/jobs/$1.bsub"
