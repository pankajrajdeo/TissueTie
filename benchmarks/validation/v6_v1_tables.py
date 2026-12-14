import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
import v1_collect as C

SRC = sys.argv[1]
OUT = f"{ROOT}/results/validation"
C.RAW = f"{SRC}/other/V1/out"
C.COHORTS = ["Untouched"]
sections = [r["section"] for r in csv.DictReader(open(f"{HERE}/v6_section_info.tsv"), delimiter="\t")]
eligible = {}
for r in csv.DictReader(open(f"{OUT}/V6_consensus.tsv"), delimiter="\t"):
    eligible[r["section"]] = r["eligible"]
cohort_of = {s: "Untouched" for s in sections}
runs = C.build_runs(sections, cohort_of, eligible)
C.write(f"{OUT}/V6_V1_runs.tsv", C.RUN_COLUMNS, runs)
C.write(f"{OUT}/V6_V1_decisions.tsv", C.decision_columns(), C.decisions(runs))
print(len(runs), "runs", sum(r["status"] == "ok" for r in runs), "ok")
