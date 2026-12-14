#!/bin/bash
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
RES=$HERE/../../results/comparators
B=<projects>/LungMAP_Histopathology/deploy/cluster/bmi
"$HERE/pull.sh" | tail -1
$B ssh 'cd <work>/comparators/work; tar czf ../indep_pull.tgz indep/*_indep.json' > /dev/null 2>&1
rm -rf "$HERE/dev/indep" && mkdir -p "$HERE/dev/indep"
$B get <work>/comparators/indep_pull.tgz "$HERE/dev/indep_pull.tgz" > /dev/null 2>&1
tar xzf "$HERE/dev/indep_pull.tgz" -C "$HERE/dev/indep"
python3 "$HERE/common/collect.py" "$HERE/dev/pulled/runs" "$HERE/dev/out" | tail -1
python3 "$HERE/common/report.py" "$HERE/dev/out/sections.tsv" "$HERE/dev/out/report.md" "$HERE/../../results/measurement_calibration/placement_rerun.tsv"
python3 "$HERE/common/indep_report.py" "$HERE/dev/indep/indep" "$HERE/dev/out/sections.tsv" "$HERE/dev/out/indep.md" > /dev/null
$B ssh 'cd <work>/comparators/work; tar czf ../indepc_pull.tgz indep_consensus/*_indep.json indep_consensus/*_windows.tsv indep_consensus/*_windows.json rescore/projective.json' > /dev/null 2>&1
rm -rf "$HERE/dev/indepc" && mkdir -p "$HERE/dev/indepc"
$B get <work>/comparators/indepc_pull.tgz "$HERE/dev/indepc.tgz" > /dev/null 2>&1
tar xzf "$HERE/dev/indepc.tgz" -C "$HERE/dev/indepc"
mkdir -p "$RES/scoring_windows"
cp "$HERE/dev/indepc/indep_consensus/"*_windows.json "$RES/scoring_windows/"
python3 "$HERE/common/consensus_report.py" "$HERE/dev/indepc/indep_consensus" "$RES/independent_nucleus_score.tsv" "$HERE/dev/out/sections.tsv" "$HERE/dev/out/consensus.md" "$RES/independent_nucleus_consensus_summary.tsv" "$HERE/dev/indepc/rescore/projective.json" > /dev/null
$B ssh 'cd <work>/comparators/work; tar czf ../indepci_pull.tgz indep_consensus_int/*_indep.json indep_consensus_int/*_windows.tsv' > /dev/null 2>&1
rm -rf "$HERE/dev/indepci" && mkdir -p "$HERE/dev/indepci"
$B get <work>/comparators/indepci_pull.tgz "$HERE/dev/indepci.tgz" > /dev/null 2>&1
tar xzf "$HERE/dev/indepci.tgz" -C "$HERE/dev/indepci"
python3 "$HERE/common/intermediate_consensus.py" "$HERE/dev/indepc/indep_consensus" "$HERE/dev/indepci/indep_consensus_int" "$RES" "$RES/intermediate_consensus.md" "$RES/intermediate_consensus.tsv" > /dev/null
python3 "$HERE/common/summarize.py" "$HERE/dev/out/sections.tsv" "$HERE/dev/out/summary.tsv"
cp "$HERE/dev/out/sections.tsv" "$RES/sections.tsv"
cp "$HERE/dev/out/summary.tsv" "$RES/summary.tsv"
cat "$HERE/dev/indep/indep/"*_indep.json | python3 -c "
import sys, json
dec = json.JSONDecoder()
s = sys.stdin.read(); i = 0; rows = []
while i < len(s):
    while i < len(s) and s[i].isspace(): i += 1
    if i >= len(s): break
    o, i = dec.raw_decode(s, i); rows += o
import csv
w = csv.writer(open('$RES/independent_nucleus_score.tsv', 'w', newline=''), delimiter='\t')
w.writerow(['section', 'label', 'note', 'n_windows', 'n_read', 'p50_um', 'p90_um'])
for r in rows: w.writerow([r['section'], r['label'], r['note'], r['n_windows'], r['n_read'], r['p50_um'], r['p90_um']])
"
python3 - "$RES" "$HERE" <<'PY'
import re, sys
res, here = sys.argv[1], sys.argv[2]
rep = open(f"{here}/dev/out/report.md").read()
ind = open(f"{here}/dev/out/indep.md").read()
cons = open(f"{here}/dev/out/consensus.md").read()
parts = re.split(r"(?m)^(?=## )", rep)
parts = [p for p in parts if p.strip()]
def pick(prefix):
    return [p for p in parts if p.startswith(prefix)]
order = pick("## Set 1") + [ind, cons] + pick("## Xenium sets (priority 1)") + pick("## Xenium sets (priority 2)") + pick("## Set 3") + pick("## In-house lung") + pick("## Set 2")
secondary = "\nThe tables below that compare against the shipped Explorer matrix are the secondary accuracy tables for same-section Xenium (they count gross failures); the independent nucleus score above is the primary one.\n\n"
txt = open(f"{res}/README_header.md").read() + "\n"
for p in order:
    if p.startswith("## Xenium sets (priority 1)"):
        txt += secondary
    txt += p.rstrip("\n") + "\n\n"
txt += open(f"{res}/README_footer.md").read()
open(f"{res}/RESULTS.md", "w").write(txt)
PY
wc -l "$RES/RESULTS.md"
