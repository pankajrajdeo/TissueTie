#!/bin/bash
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
B=<projects>/LungMAP_Histopathology/deploy/cluster/bmi
CMP=<work>/comparators
RES=$HERE/../../results/comparators
WHEEL="" SHA="" DRY=0 HDL=0

usage() {
  echo "usage: final_run.sh --wheel PATH --sha256 HEX [--dry-run] [--hd-lockbox]"
  echo "  --wheel      the frozen wheel the lead supplies"
  echo "  --sha256     its SHA-256; the run refuses to start unless the file matches"
  echo "  --dry-run    verify the wheel, write every job file to a temporary folder, list them, submit nothing, touch no cluster file"
  echo "  --hd-lockbox also run the seven Visium HD lockbox sets (needs the matrices fetched and prepared)"
  exit 2
}

while [ $# -gt 0 ]; do
  case $1 in
    --wheel) WHEEL=$2; shift 2;;
    --sha256) SHA=$2; shift 2;;
    --dry-run) DRY=1; shift;;
    --hd-lockbox) HDL=1; shift;;
    *) usage;;
  esac
done
[ -n "$WHEEL" ] && [ -n "$SHA" ] || usage
[ -f "$WHEEL" ] || { echo "no such wheel: $WHEEL"; exit 2; }
SHA=$(echo "$SHA" | tr 'A-F' 'a-f')
ACT=$(shasum -a 256 "$WHEEL" | cut -d' ' -f1)
if [ "$ACT" != "$SHA" ]; then
  echo "refusing: SHA-256 of $WHEEL is $ACT, not $SHA"
  exit 3
fi
S8=${SHA:0:8}
SETTING=c$S8
WNAME=$(basename "$WHEEL")
OUTDIR=$RES/final/$S8

if [ "$DRY" = 1 ]; then
  JD=$(mktemp -d)
else
  JD=$HERE/jobs_final_$S8
  rm -rf "$JD"
  mkdir -p "$JD"
fi
export JOBDIR=$JD
JOBSUB=jobs_final_$S8
SETS="xen1 xen2 set1 hdb_dev"
[ "$HDL" = 1 ] && SETS="$SETS hdb_lockbox"
NAMES=()

add() { NAMES+=("$1"); }

INV=$(mktemp)
trap 'rm -f "$INV"; if [ "$DRY" = 1 ]; then rm -rf "$JD"; fi' EXIT
if $B ssh "cd $CMP/work/runs && find . -name result.json | sed 's#^\./##'" 2>/dev/null | tr -d '\r' | grep '/result.json$' > "$INV"; then
  echo "inventory: $(wc -l < "$INV") stored results on the cluster, read only"
else
  : > "$INV"
  echo "inventory unavailable: every comparator job is listed in full"
fi

emit() {
  local TOOL=$1 SET_=$2 SET=$3 WALL=$4 PLANTED=$5 PAR=$6 START=$7 IDX
  IDX=$(python3 "$HERE/common/missing_indices.py" "$HERE/lists/$SET.txt" "$INV" $SET $TOOL $SET_ $START $PLANTED)
  [ -z "$IDX" ] && return 0
  INDEXES=$IDX "$HERE/mkrun.sh" $TOOL $SET_ $SET $WALL $PLANTED $PAR $START > /dev/null
  add ${TOOL}_${SET_}_${SET}_${START}_${PLANTED}
}

"$HERE/mkjob.sh" final_env_$S8 none 8000 0:30 "bash common/install_wheel.sh $S8 $SHA $WNAME" > /dev/null
ENV_JOB=final_env_$S8

for SET in $SETS; do
  case $SET in set1|hdb*) PAR=3;; *) PAR=4;; esac
  for START in A B; do
    emit tissuetie $SETTING $SET 4:00 none $PAR $START
  done
done

for SET in set3t set3x; do
  while read P; do
    emit tissuetie $SETTING $SET 4:00 $P 3 A
  done < "$HERE/planted_names.txt"
done

export SKIP_EXISTING=1
for SET in xen1 xen2; do
  while read TOOL SET_ WALL PAR START; do
    [ "$TOOL" = tissuetie ] && continue
    emit $TOOL $SET_ $SET $WALL none $PAR $START
  done < "$HERE/xen_specs.txt"
done
while read TOOL SET_ WALL PAR START; do
  emit $TOOL $SET_ set1 $WALL none $PAR $START
done < <(grep -v '^tissuetie' "$HERE/set2_specs.txt")
for SET in $SETS; do
  case $SET in hdb*)
    while read TOOL SET_ WALL PAR START; do
      [ "$TOOL" = tissuetie ] && continue
      emit $TOOL $SET_ $SET $WALL none $PAR $START
    done < "$HERE/hdb_specs.txt";;
  esac
done
for SET in set3t set3x; do
  NAMES_FILE=$HERE/planted_names.txt
  if [ "$SET" = set3x ]; then
    NAMES_FILE=$(mktemp)
    printf 'flip\noffset10pct\nrot180\n' > "$NAMES_FILE"
  fi
  while read TOOL SET_ WALL PAR; do
    while read P; do
      emit $TOOL $SET_ $SET $WALL $P $PAR B
    done < "$NAMES_FILE"
  done < "$HERE/planted_specs.txt"
done
while read P; do
  IDX=$(python3 "$HERE/common/missing_indices.py" "$HERE/lists/set3x.txt" "$INV" set3h histoalign default A $P)
  [ -z "$IDX" ] && continue
  "$HERE/mkjob.sh" histoalign_default_set3hx_A_$P ha 32000 4:00 "read WD ID < <(sed -n \${LSB_JOBINDEX}p lists/set3x.txt); python common/runner.py histoalign \$CMP/work/\$WD/\$ID/inputs.json --setting default --planted $P --start A --planted_side he --out \$CMP/work/runs/set3h/histoalign/default/A/$P/\$ID --skip_existing" "$IDX%2" > /dev/null
  add histoalign_default_set3hx_A_$P
done < "$HERE/planted_names.txt"
unset SKIP_EXISTING

for SET in $SETS; do
  case $SET in
    hdb_dev) N=1; L=hdb_dev;;
    hdb_lockbox) N=7; L=hdb_lockbox;;
    *) continue;;
  esac
  "$HERE/mkjob.sh" hdshipped_${S8}_$SET none 32000 4:00 "ID=\$(sed -n \${LSB_JOBINDEX}p lists/$L.txt); ./hd_shipped_frame.sh \$ID $SET $S8" "1-$N%1" > /dev/null
  add hdshipped_${S8}_$SET
done

INDEP_CMD='ID=$(sed -n ${LSB_JOBINDEX}p lists/indep_final.txt); mkdir -p $CMP/work/indep_final; case $ID in crc_P*) INP=$CMP/work/set1/$ID/inputs.json; RUNS=("$CMP/work/runs/set1/*/*/A/none" "$CMP/work/runs/set1/tissuetie/c7f2df43/B/none" "$CMP/work/runs/set1/tissuetie/'$SETTING'/B/none");; kidney_ccrcc|lymph_node_5k|mouse_femur_formic|pancreas_cancer) INP=$CMP/work/xen/$ID/inputs.json; RUNS=("$CMP/work/runs/xen2/*/*/A/none" "$CMP/work/runs/xen2/tissuetie/c7f2df43/B/none" "$CMP/work/runs/xen2/tissuetie/'$SETTING'/B/none");; *) INP=$CMP/work/xen/$ID/inputs.json; RUNS=("$CMP/work/runs/xen1/*/*/A/none" "$CMP/work/runs/xen1/tissuetie/c7f2df43/B/none" "$CMP/work/runs/xen1/tissuetie/'$SETTING'/B/none");; esac; python common/indep_score.py --section $ID --inputs $INP --runs "${RUNS[@]}" --out $CMP/work/indep_final --shift_test'
"$HERE/mkjob.sh" final_indep_$S8 cmp_seg 24000 3:00 "$INDEP_CMD" "1-$(wc -l < "$HERE/lists/indep_final.txt")%6" > /dev/null
INDEP_JOB=final_indep_$S8

"$HERE/mkjob.sh" final_cost_$S8 torch 32000 6:00 "python compare_tools.py --out \$CMP/work/cost_$S8 --env \$TT/venvs/tt_pkg_$S8 \$TT/venvs/ha crc_P1 heart breast_rep1 brain_gbm" > /dev/null
COST_JOB=final_cost_$S8

echo "frozen wheel $S8, SHA-256 $SHA verified against $WHEEL"
echo "job files in $JD"
printf '%-52s %-22s %-6s %s\n' job array wall "command (tail)"
for f in "$JD"/*.bsub; do
  n=$(basename "$f" .bsub)
  j=$(grep -h '^#BSUB -J' "$f" | sed 's/#BSUB -J //; s/"//g; s/^ttcmp_//')
  w=$(grep -h '^#BSUB -W' "$f" | sed 's/#BSUB -W //')
  c=$(tail -1 "$f" | cut -c1-110)
  printf '%-52s %-22s %-6s %s\n' "$n" "$(echo ${j#*[} | tr -d ' ')" "$w" "$c"
done
echo "$(ls "$JD" | wc -l) job files: 1 environment, $((${#NAMES[@]})) run jobs, 1 scoring array, 1 same-node cost job"
[ "$HDL" = 1 ] && echo "with --hd-lockbox: prep_hdb_lockbox (7 sets) is submitted first and waited for"
echo "stages: environment, runs (comparators reuse any result.json already present), scoring, same-node cost, report into $OUTDIR"
if [ "$DRY" = 1 ]; then
  echo "dry run: nothing submitted, nothing written outside $JD"
  exit 0
fi

wait_idle() {
  local n
  while :; do
    n=$($B ssh 'bjobs -w 2>/dev/null | grep -c ttcmp_' 2>/dev/null | grep -oE '^[0-9]+' | head -1)
    [ "${n:-1}" = "0" ] && break
    sleep 120
  done
}

$B ssh "mkdir -p $CMP/wheel_$S8"
$B put "$WHEEL" "$CMP/wheel_$S8/$WNAME" > /dev/null
"$HERE/push.sh"
$B put "$HERE/../calibration/compare_tools.py" "$CMP/code/compare_tools.py" > /dev/null
export JOBSUB
"$HERE/submit_many.sh" $ENV_JOB
wait_idle
$B ssh "test -f $CMP/wheel_$S8/FROZEN.txt" > /dev/null 2>&1 || { echo "the environment job did not finish; stopping"; exit 4; }

if [ "$HDL" = 1 ]; then
  cp "$HERE/jobs/prep_hdb_lockbox.bsub" "$JD/"
  "$HERE/submit_many.sh" prep_hdb_lockbox
  wait_idle
fi
"$HERE/submit_many.sh" "${NAMES[@]}"
wait_idle
"$HERE/submit_many.sh" $INDEP_JOB
wait_idle
"$HERE/submit_many.sh" $COST_JOB
wait_idle

"$HERE/pull.sh" | tail -1
mkdir -p "$OUTDIR" "$RES/scoring_windows"
for pair in "indep_final:indepf" "indep_consensus:indepc"; do
  src=${pair%%:*}; dst=${pair##*:}
  $B ssh "cd $CMP/work; tar czf ../${dst}_pull.tgz $src/*_indep.json $src/*_windows.tsv $src/*_windows.json" > /dev/null 2>&1
  rm -rf "$HERE/dev/$dst"; mkdir -p "$HERE/dev/$dst"
  $B get $CMP/${dst}_pull.tgz "$HERE/dev/$dst.tgz" > /dev/null 2>&1
  tar xzf "$HERE/dev/$dst.tgz" -C "$HERE/dev/$dst"
done
cp "$HERE/dev/indepf/indep_final/"*_windows.json "$RES/scoring_windows/"
$B ssh "cd $CMP/work/runs; find hdb_dev hdb_lockbox -name summary.tsv -path '*tissuetie_shipped_frame_reference*' 2>/dev/null | tar czf ../hdsum_pull.tgz -T -" > /dev/null 2>&1 || true
rm -rf "$HERE/dev/hdsum"; mkdir -p "$HERE/dev/hdsum"
$B get $CMP/work/hdsum_pull.tgz "$HERE/dev/hdsum.tgz" > /dev/null 2>&1 && tar xzf "$HERE/dev/hdsum.tgz" -C "$HERE/dev/hdsum" || true
$B get $CMP/work/cost_$S8/compare.tsv "$HERE/dev/cost_$S8.tsv" > /dev/null 2>&1 || true
python3 "$HERE/common/collect.py" "$HERE/dev/pulled/runs" "$HERE/dev/out_final" | tail -1
python3 "$HERE/common/report.py" "$HERE/dev/out_final/sections.tsv" "$OUTDIR/report.md" "$RES/../measurement_calibration/placement_rerun.tsv"
cp "$HERE/dev/out_final/sections.tsv" "$OUTDIR/sections.tsv"
python3 "$HERE/common/final_report.py" "$HERE/dev/indepc/indep_consensus" "$HERE/dev/indepf/indep_final" "$HERE/dev/out_final/sections.tsv" "$HERE/dev/hdsum" "$HERE/dev/cost_$S8.tsv" "$S8" "$OUTDIR"
echo "report written to $OUTDIR"
