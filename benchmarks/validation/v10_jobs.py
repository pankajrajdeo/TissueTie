import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
V10 = "<work>/validation/V10"
PY = "<work>/LungChat/venvs/encoder/bin/python"
QUEUE = os.environ.get("V10_QUEUE", "gpu-a100")
OUT = "out_grid1e6"


def sections():
    return [ln.split() for ln in open(f"{HERE}/v6_v1_sections.txt") if ln.strip()]


def with_targets():
    return {ln.split("\t")[0] for ln in open(f"{HERE}/v10_expression.tsv") if ln.strip()}


def section_lines(kind):
    have = with_targets()
    rows = [r for r in sections() if kind == "all" or (r[0] in have) == (kind == "targets")]
    return "".join(f"{r[0]}\t{r[1]}\tUntouched\n" for r in rows), len(rows)


def header(name, n, par, mem, wall, cpu, gpu):
    lines = [
        "#!/bin/bash",
        f'#BSUB -J "ttval_v10_{name}[1-{n}]%{par}"' if n > 1 else f'#BSUB -J "ttval_v10_{name}"',
        f"#BSUB -o {V10}/logs/{name}.%J.%I.out" if n > 1 else f"#BSUB -o {V10}/logs/{name}.%J.out",
        f"#BSUB -e {V10}/logs/{name}.%J.%I.err" if n > 1 else f"#BSUB -e {V10}/logs/{name}.%J.err",
        f"#BSUB -q {QUEUE if gpu else 'normal'}",
    ]
    if gpu:
        lines.append(f'#BSUB -gpu "num=1:gmem={gpu}"')
    lines += [
        f"#BSUB -n {cpu}",
        f"#BSUB -M {mem}",
        f'#BSUB -R "rusage[mem={mem}] span[hosts=1]"',
        f"#BSUB -W {wall}",
        ". <work>/comparators/code/env/common.sh",
        "export TMPDIR=/tmp",
        "export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1",
        f"export OMP_NUM_THREADS={cpu} OPENBLAS_NUM_THREADS={cpu} MKL_NUM_THREADS={cpu} NUMEXPR_NUM_THREADS={cpu}",
        f"cd {V10}/code",
    ]
    return lines


def run_line(lst, out, extra=""):
    return (f"ID=$(sed -n ${{LSB_JOBINDEX}}p {V10}/code/{lst} | cut -f1)\n"
            f"{PY} {V10}/code/v10_section.py --section $ID --sections {V10}/code/sections_all.tsv --expression {V10}/code/v10_expression.tsv --out {V10}/{out} {extra}")


def stage_smoke():
    lines = header("smoke", 1, 1, 32000, "0:40", 8, "20G")
    lines.append(f"{PY} {V10}/code/v10_section.py --section lung_nsclc_io --sections {V10}/code/sections_all.tsv --expression {V10}/code/v10_expression.tsv --out {V10}/smoke --ncells 200 --only vendor")
    return "smoke", "\n".join(lines) + "\n"


def stage_run():
    n = section_lines("targets")[1]
    lines = header("run", n, 3, 32000, "6:00", 8, "20G")
    lines.append(run_line("sections_targets.tsv", OUT))
    return "run", "\n".join(lines) + "\n"


def stage_status():
    n = section_lines("notargets")[1]
    lines = header("status", n, 4, 4000, "0:10", 1, None)
    lines.append(run_line("sections_notargets.tsv", OUT))
    return "status", "\n".join(lines) + "\n"


STAGES = {"smoke": stage_smoke, "run": stage_run, "status": stage_status}

if __name__ == "__main__":
    what = sys.argv[1]
    if what == "sections":
        sys.stdout.write(section_lines(sys.argv[2])[0])
    else:
        os.makedirs(sys.argv[2], exist_ok=True)
        name, text = STAGES[what]()
        open(f"{sys.argv[2]}/{name}.bsub", "w").write(text)
        print(name)
