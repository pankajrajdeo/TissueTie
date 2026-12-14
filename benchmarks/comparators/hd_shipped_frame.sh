#!/bin/bash
SET=$1; CELL=$2; S8=$3
. <work>/comparators/code/env/common.sh
R="<benchmark_archive>"
D="$R/sets/$SET"
O=$CMP/work/runs/$CELL/tissuetie_shipped_frame_reference/c$S8/$SET
rm -rf "$O"; mkdir -p "$O"
read MPP REF < <(python3 - "$D" <<'P'
import json, sys
d = sys.argv[1]
a = json.load(open(d + "/binned_outputs/square_008um/spatial/scalefactors_json.json"))
b = json.load(open(d + "/binned_outputs/square_002um/spatial/scalefactors_json.json"))
print(repr(float(a["microns_per_pixel"])), repr(float(b["microns_per_pixel"]) / float(b["tissue_hires_scalef"])))
P
)
BTF=$(ls "$D"/*_tissue_image.btf)
/usr/bin/time -v $TT/venvs/tt_pkg_$S8/bin/tissuetie --threads 8 align "$D/binned_outputs" --image "$BTF" --um-per-px $MPP --bin-size 8 --reference "$D/binned_outputs/square_002um/spatial/tissue_hires_image.png" --reference-um-per-px $REF --reference-kind brightfield --out "$O/bin_8" --section $SET --no-overlay > "$O/bin_8.out" 2> "$O/bin_8.err" || echo "exit $?" >> "$O/status.txt"
