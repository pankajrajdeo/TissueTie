#!/bin/bash
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
B=$ROOT/../LungMAP_Histopathology/deploy/cluster/bmi
V1=<work>/validation/V1
MODE=${1:?main, sweep, parity or test}
ONE=${2:-}
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/code"
python3 - "$ROOT" "$T/code/v1_sections.txt" <<'PY'
import csv, sys
root, out = sys.argv[1:3]
elig = {r["section_id"]: r["eligible"] for r in csv.DictReader(open(f"{root}/results/manuscript/tables/T1_benchmark_composition.tsv"), delimiter="\t")}
rows = []
for name, lst in (("xen1", "xen1"), ("xen2", "xen2"), ("set1", None)):
    ids = [l.strip() for l in open(f"{root}/benchmarks/comparators/lists/{lst}.txt")] if lst else ["crc_P1", "crc_P2", "crc_P5"]
    rows += [(i, name) for i in ids]
seen = []
for i, s in rows:
    if i not in [x[0] for x in seen] and i in elig:
        seen.append((i, s))
with open(out, "w") as f:
    for i, s in seen:
        f.write(f"{i} {s} {elig[i]}\n")
print(len(seen), "sections", file=sys.stderr)
PY
cp "$HERE"/v1_section.py "$HERE"/v1_parity.py "$T/code/" 2>/dev/null || cp "$HERE"/v1_section.py "$T/code/"
N=$(wc -l < "$T/code/v1_sections.txt")
header() {
  echo '#!/bin/bash'
  echo "#BSUB -J \"$1\""
  echo "#BSUB -o $V1/logs/$2.%J$3.out"
  echo "#BSUB -e $V1/logs/$2.%J$3.err"
  echo "#BSUB -q normal"
  echo "#BSUB -n 8"
  echo "#BSUB -M $4"
  echo "#BSUB -R \"rusage[mem=$4] span[hosts=1]\""
  echo "#BSUB -W $5"
  echo '. <work>/comparators/code/env/common.sh'
  echo 'export OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 MKL_NUM_THREADS=8 NUMEXPR_NUM_THREADS=8'
  echo 'V=$TT/venvs/tt_pkg_936bc65f'
  echo "V1=$V1"
}
case $MODE in
  main|sweep)
    { header "ttval_v1_$MODE[1-$N]%${V1_PAR:-8}" $MODE ".%I" 32000 ${V1_WALL:-10:00}
      echo 'ID=$(sed -n ${LSB_JOBINDEX}p $V1/code/v1_sections.txt | cut -d" " -f1)'
      echo "\$V/bin/python \$V1/code/v1_section.py --section \$ID --part $MODE --sections \$V1/code/v1_sections.txt --out \$V1/out"
    } > "$T/code/$MODE.bsub";;
  test)
    { header "ttval_v1_test_$ONE" test_$ONE "" 32000 4:00
      echo "\$V/bin/python \$V1/code/v1_section.py --section $ONE --part ${3:-main} --sections \$V1/code/v1_sections.txt --out \$V1/out_test ${4:+--only $4}"
    } > "$T/code/test.bsub";;
  parity)
    { header "ttval_v1_parity" parity "" 32000 6:00
      echo "\$V/bin/python \$V1/code/v1_parity.py --sections \$V1/code/v1_sections.txt --out \$V1/out"
    } > "$T/code/parity.bsub";;
esac
COPYFILE_DISABLE=1 tar -C "$T" -czf "$T/code.tgz" code
$B ssh "mkdir -p $V1/logs $V1/out $V1/out_test $V1/work $V1/code"
$B put "$T/code.tgz" $V1/code.tgz > /dev/null
$B ssh "cd $V1 && tar -xzf code.tgz && rm code.tgz && bsub < code/$MODE.bsub"
