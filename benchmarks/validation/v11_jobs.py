import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
V11 = "<work>/validation/V11"
N = sum(1 for ln in open(f"{HERE}/v6_v1_sections.txt") if ln.strip())


def job(name, mem, wall, body, n, par, cpu=8):
    lines = [
        "#!/bin/bash",
        f'#BSUB -J "ttval_v11_{name}[1-{n}]%{par}"',
        f"#BSUB -o {V11}/logs/{name}.%J.%I.out",
        f"#BSUB -e {V11}/logs/{name}.%J.%I.err",
        "#BSUB -q normal",
        "#BSUB -sp 1",
        f"#BSUB -n {cpu}",
        f"#BSUB -M {mem}",
        f'#BSUB -R "rusage[mem={mem}] span[hosts=1]"',
        f"#BSUB -W {wall}",
        ". <work>/comparators/code/env/common.sh",
        ". $TT/venvs/tt_pkg_936bc65f/bin/activate",
        f"export OMP_NUM_THREADS={cpu} OPENBLAS_NUM_THREADS={cpu} MKL_NUM_THREADS={cpu} NUMEXPR_NUM_THREADS={cpu}",
        "cd <work>/comparators/code",
        body,
    ]
    return name, "\n".join(lines) + "\n"


def section_body(out, extra=""):
    return (f"ID=$(sed -n ${{LSB_JOBINDEX}}p {V11}/code/v6_v1_sections.txt | cut -d' ' -f1); "
            f"python {V11}/code/v11_section.py --section $ID --sections {V11}/code/v6_v1_sections.txt --out {V11}/{out}{extra}")


def stage_test():
    body = (f"python {V11}/code/v11_section.py --section kidney_prcc --sections {V11}/code/v6_v1_sections.txt "
            f"--out {V11}/test_out --default_only")
    yield job("test", 32000, "2:00", body, 1, 1)


def stage_check():
    yield job("check", 32000, "10:00", section_body("out"), N, 6)


STAGES = {"test": stage_test, "check": stage_check}

if __name__ == "__main__":
    stage, out = sys.argv[1:3]
    os.makedirs(out, exist_ok=True)
    for name, text in STAGES[stage]():
        with open(f"{out}/{name}.bsub", "w") as f:
            f.write(text)
        print(name)
