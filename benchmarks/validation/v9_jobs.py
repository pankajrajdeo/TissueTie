import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
V9 = "<work>/validation/V9"
CMPD = "<work>/comparators"
WHEEL = "c936bc65f"
LISTS = f"{V9}/code/lists"
RUNS = " ".join([f'"$CMP/work/runs/v6x/histoalign/default/A/none"', f'"$CMP/work/runs/v6x/tissuetie/{WHEEL}/A/none"', f'"$CMP/work/runs/v6x/tissuetie/{WHEEL}/B/none"'])


def job(name, venv, mem, wall, body, lst, par, cpu=8):
    n = sum(1 for _ in open(f"{HERE}/v9_lists/{lst}"))
    lines = [
        "#!/bin/bash",
        f'#BSUB -J "ttval_v9_{name}[1-{n}]%{par}"',
        f"#BSUB -o {V9}/logs/{name}.%J.%I.out",
        f"#BSUB -e {V9}/logs/{name}.%J.%I.err",
        "#BSUB -q normal",
        "#BSUB -sp 1",
        f"#BSUB -n {cpu}",
        f"#BSUB -M {mem}",
        f'#BSUB -R "rusage[mem={mem}] span[hosts=1]"',
        f"#BSUB -W {wall}",
        ". <work>/comparators/code/env/common.sh",
        f". $TT/venvs/{venv}/bin/activate",
        f"export OMP_NUM_THREADS={cpu} OPENBLAS_NUM_THREADS={cpu} MKL_NUM_THREADS={cpu} NUMEXPR_NUM_THREADS={cpu}",
        f"cd {CMPD}/code",
        f"ID=$(sed -n ${{LSB_JOBINDEX}}p {LISTS}/{lst})",
        body,
    ]
    return name, "\n".join(lines) + "\n"


def stage_prep():
    yield job("prep", "tt_pkg_936bc65f", 40000, "3:00", f"python {V9}/code/v9_prep.py $ID", "sections.txt", 4, cpu=4)


def stage_count():
    yield job("count", "cmp_seg", 24000, "1:00", f"python {V9}/code/v9_extended.py --section $ID --inputs {V9}/xen/$ID/inputs.json --out {V9}/count60 --nwin 60 --count_only", "sections.txt", 4)


def stage_test():
    body = (f"python {V9}/code/v9_extended.py --section $ID --inputs $CMP/work/xen/$ID/inputs.json --out {V9}/test_dev --nwin 5 "
            f'--runs "$CMP/work/runs/xen1/histoalign/default/A/none" "$CMP/work/runs/xen1/tissuetie/{WHEEL}/A/none"')
    yield job("test", "cmp_seg", 24000, "1:00", body, "test_section.txt", 1)


def stage_extended():
    body = f"python {V9}/code/v9_extended.py --section $ID --inputs {V9}/xen/$ID/inputs.json --out {V9}/indep_extended --runs {RUNS}"
    yield job("extended", "cmp_seg", 24000, "8:00", body, "sections.txt", 4)


STAGES = {"prep": stage_prep, "count": stage_count, "test": stage_test, "extended": stage_extended}

if __name__ == "__main__":
    stage, out = sys.argv[1:3]
    os.makedirs(out, exist_ok=True)
    for name, text in STAGES[stage]():
        with open(f"{out}/{name}.bsub", "w") as f:
            f.write(text)
        print(name)
