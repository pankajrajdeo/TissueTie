import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
V6 = "<work>/validation/V6"
LIST = f"{V6}/code/lists/xenv6.txt"
PAIRS = f"{V6}/code/lists/xenv6_pairs.txt"
WHEEL = "c936bc65f"
PLANTED = ["crop70", "flip", "offset10pct", "rot180", "rot30", "rot5", "rot90", "scale1.1", "warp"]
N = sum(1 for _ in open(f"{HERE}/v6_lists/xenv6.txt"))


def job(name, venv, mem, wall, body, par, cpu=8, ncount=None):
    n = ncount or N
    lines = [
        "#!/bin/bash",
        f'#BSUB -J "ttval_v6_{name}[1-{n}]%{par}"',
        f"#BSUB -o {V6}/logs/{name}.%J.%I.out",
        f"#BSUB -e {V6}/logs/{name}.%J.%I.err",
        "#BSUB -q normal",
        "#BSUB -sp 1",
        f"#BSUB -n {cpu}",
        f"#BSUB -M {mem}",
        f'#BSUB -R "rusage[mem={mem}] span[hosts=1]"',
        f"#BSUB -W {wall}",
        ". <work>/comparators/code/env/common.sh",
        f". $TT/venvs/{venv}/bin/activate",
        f"export OMP_NUM_THREADS={cpu} OPENBLAS_NUM_THREADS={cpu} MKL_NUM_THREADS={cpu} NUMEXPR_NUM_THREADS={cpu} ITK_GLOBAL_DEFAULT_NUMBER_OF_THREADS={cpu}",
        "cd <work>/comparators/code",
        body,
    ]
    return name, "\n".join(lines) + "\n"


def settings():
    return list(csv.DictReader(open(f"{HERE}/v6_settings.tsv"), delimiter="\t"))


def run_cmd(tool, setting, start, planted="none", run_set="v6x", side=None, lst=LIST, pair=False):
    out = f"$CMP/work/runs/{run_set}/{tool}/{setting}/{start}/{planted}/$ID"
    flag = f" --planted_side {side}" if side else ""
    if pair:
        read = f"read WD ID < <(sed -n ${{LSB_JOBINDEX}}p {lst}); "
        inp = "$CMP/work/$WD/$ID/inputs.json"
    else:
        read = f"ID=$(sed -n ${{LSB_JOBINDEX}}p {lst}); "
        inp = "$CMP/work/xen/$ID/inputs.json"
    return f"{read}python common/runner.py {tool} {inp} --setting {setting} --planted {planted} --start {start}{flag} --out {out} --skip_existing"


def stage_prep():
    yield job("prep", "tt_pkg_936bc65f", 40000, "3:00", f"ID=$(sed -n ${{LSB_JOBINDEX}}p {LIST}); python {V6}/code/v6_prep.py $ID", 4)


def stage_runs():
    for s in settings():
        for start in ("A", "B"):
            yield job(f"run_{s['tool_id']}_{s['setting']}_{start}", "torch", 32000, s["wall_limit_hours"], run_cmd(s["tool_id"], s["setting"], start), int(s["array_parallelism"]))


def stage_planted():
    for p in PLANTED:
        yield job(f"pl_tissuetie_{p}", "torch", 32000, "4:00", run_cmd("tissuetie", WHEEL, "A", p, "v6t", pair=True, lst=PAIRS), 3)
    yield job("pl_tissuetie_crophe", "torch", 32000, "4:00", run_cmd("tissuetie", WHEEL, "A", "crop70", "v6h", side="he", pair=True, lst=PAIRS), 3)
    for p in PLANTED:
        yield job(f"pl_histoalign_{p}", "ha", 32000, "4:00", run_cmd("histoalign", "default", "A", p, "v6h", side="he", pair=True, lst=PAIRS), 2)


def stage_perpiece():
    runs = "$CMP/work/runs/v6h/histoalign/default/A"
    body = f"RUNS={runs}; python tools/histoalign/per_piece.py {V6}/perpiece_flip.json $(while read WD ID; do echo $RUNS/flip/$ID; done < {PAIRS}) && python tools/histoalign/per_piece.py {V6}/perpiece_warp.json $(while read WD ID; do echo $RUNS/warp/$ID; done < {PAIRS})"
    n, text = job("perpiece", "ha", 16000, "1:00", body, 1, ncount=1)
    yield n, text.replace("[1-1]%1", "")


def stage_indep():
    body = (f"ID=$(sed -n ${{LSB_JOBINDEX}}p {LIST}); mkdir -p $CMP/work/indep_final; python common/indep_score.py --section $ID --inputs $CMP/work/xen/$ID/inputs.json "
            f'--runs "$CMP/work/runs/v6x/*/*/A/none" "$CMP/work/runs/v6x/tissuetie/{WHEEL}/B/none" --out $CMP/work/indep_final --shift_test')
    yield job("indep", "cmp_seg", 24000, "3:00", body, 6)


def stage_v1():
    body = f"ID=$(sed -n ${{LSB_JOBINDEX}}p {V6}/code/v6_v1_sections.txt | cut -d' ' -f1); python {V6}/code/v6_v1_section.py --section $ID --part main --sections {V6}/code/v6_v1_sections.txt --out {V6}/V1/out"
    yield job("v1", "tt_pkg_936bc65f", 32000, "10:00", body, 6)


def stage_v3():
    body = (f"ID=$(sed -n ${{LSB_JOBINDEX}}p {LIST}); mkdir -p {V6}/V3/nuclei {V6}/V3/placed {V6}/V3/out_v3; python $CMP/code/common/nuclei_export.py --inputs $CMP/work/xen/$ID/inputs.json --out {V6}/V3/nuclei/$ID.npy && "
            f"python {V6}/code/v6_v3_run.py placements --section $ID && python {V6}/code/v6_v3_run.py assignment --section $ID")
    yield job("v3", "tt_pkg_936bc65f", 40000, "3:00", body, 4, cpu=4)


STAGES = {"prep": stage_prep, "runs": stage_runs, "planted": stage_planted, "perpiece": stage_perpiece, "indep": stage_indep, "v1": stage_v1, "v3": stage_v3}

if __name__ == "__main__":
    stage, out = sys.argv[1:3]
    os.makedirs(out, exist_ok=True)
    for name, text in STAGES[stage]():
        with open(f"{out}/{name}.bsub", "w") as f:
            f.write(text)
        print(name)
