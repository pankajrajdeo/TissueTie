. <work>/comparators/code/env/common.sh
. $TT/venvs/tt_pkg_50f744c/bin/activate
D=<benchmark_archive>/LungMAP/H\&E/histopathology/TissueTie_benchmark/sets/crc_P1
S=$CMP/work/diag_tt_truth
rm -rf $S; mkdir -p $S/bundle/morphology_focus
for f in nucleus_boundaries.parquet cells.parquet experiment.xenium; do ln -s "$D/$f" $S/bundle/$f; done
ln -s "$D/morphology_focus_0000.ome.tif" $S/bundle/morphology_focus/morphology_focus_0000.ome.tif
cp "$D/Xenium_V1_Human_Colon_Cancer_P1_CRC_Add_on_FFPE_he_imagealignment.csv" $S/truth_alignment.csv
tissuetie --threads 8 align $S/bundle --image "$D/Xenium_V1_Human_Colon_Cancer_P1_CRC_Add_on_FFPE_he_image.ome.tif" --um-per-px 0.2737768 --out $S/project --section crc_P1 --reference $S/bundle/morphology_focus/morphology_focus_0000.ome.tif --reference-um-per-px 0.2125 --no-overlay --alignment $S/truth_alignment.csv 2>&1 | tail -25 | cut -c1-600
