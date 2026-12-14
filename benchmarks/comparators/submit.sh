#!/bin/bash
B=<projects>/LungMAP_Histopathology/deploy/cluster/bmi
$B ssh "cd <work>/comparators && bsub < code/jobs/$1.bsub"
