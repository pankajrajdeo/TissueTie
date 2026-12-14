import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
V7 = "<work>/validation/V7"


def untouched():
    return [(r[0], r[1], "Untouched") for r in (ln.split() for ln in open(f"{HERE}/v6_v1_sections.txt") if ln.strip())]


def development():
    cohort = {r["section_id"]: r["cohort"] for r in csv.DictReader(open(f"{ROOT}/results/validation/raw/cohorts_T1_benchmark_composition.tsv"), delimiter="\t")}
    rows, seen = [], set()
    for name, lst in (("xen1", "xen1"), ("xen2", "xen2"), ("set1", None)):
        ids = [ln.strip() for ln in open(f"{ROOT}/benchmarks/comparators/lists/{lst}.txt")] if lst else ["crc_P1", "crc_P2", "crc_P5"]
        for i in ids:
            if i not in seen and i in cohort:
                seen.add(i)
                rows.append((i, name, cohort[i]))
    return rows


GROUPS = {"untouched": untouched, "development": development}


def sections_text(group):
    return "".join("\t".join(r) + "\n" for r in GROUPS[group]())


def header(name, n, par, mem, wall, cpu, lo=1):
    lines = [
        "#!/bin/bash",
        f'#BSUB -J "ttval_v7_{name}[{lo}-{n}]%{par}"',
        f"#BSUB -o {V7}/logs/{name}.%J.%I.out",
        f"#BSUB -e {V7}/logs/{name}.%J.%I.err",
        "#BSUB -q normal",
        "#BSUB -sp 1",
        f"#BSUB -n {cpu}",
        f"#BSUB -M {mem}",
        f'#BSUB -R "rusage[mem={mem}] span[hosts=1]"',
        f"#BSUB -W {wall}",
        ". <work>/comparators/code/env/common.sh",
    ]
    return lines


def stage_check(group, lo=1, label=""):
    n = len(GROUPS[group]())
    body = [
        f". $TT/venvs/tt_pkg_936bc65f/bin/activate",
        "export OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 MKL_NUM_THREADS=8 NUMEXPR_NUM_THREADS=8",
        f"cd {V7}/code",
        f"ID=$(sed -n ${{LSB_JOBINDEX}}p {V7}/code/sections_{group}.tsv | cut -f1)",
        f"python {V7}/code/v7_section.py --section $ID --sections {V7}/code/sections_{group}.tsv --settings {V7}/code/v6_settings.tsv --out {V7}/out_{group}",
    ]
    return f"check_{group}{label}", "\n".join(header(f"check_{group}{label}", n, 6, 32000, "10:00", 8, lo) + body) + "\n"


def stage_b2(group):
    n = len(GROUPS[group]())
    body = [
        ". $TT/venvs/ha/bin/activate",
        "export OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 MKL_NUM_THREADS=8 NUMEXPR_NUM_THREADS=8 ITK_GLOBAL_DEFAULT_NUMBER_OF_THREADS=8",
        f"cd {V7}/code",
        f"ID=$(sed -n ${{LSB_JOBINDEX}}p {V7}/code/sections_{group}.tsv | cut -f1)",
        f"python {V7}/code/v7_histoalign_check.py --section $ID --sections {V7}/code/sections_{group}.tsv --out {V7}/out_b2",
    ]
    return f"b2_{group}", "\n".join(header(f"b2_{group}", n, 6, 32000, "6:00", 8) + body) + "\n"


def stage_b2_self(group):
    n = len(GROUPS[group]())
    body = [
        ". $TT/venvs/ha/bin/activate",
        "export OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 MKL_NUM_THREADS=8 NUMEXPR_NUM_THREADS=8 ITK_GLOBAL_DEFAULT_NUMBER_OF_THREADS=8",
        f"cd {V7}/code",
        f"ID=$(sed -n ${{LSB_JOBINDEX}}p {V7}/code/sections_{group}.tsv | cut -f1)",
        f"python {V7}/code/v7_self_check.py --section $ID --sections {V7}/code/sections_{group}.tsv --out {V7}/out_b2_self",
    ]
    return f"b2_self_{group}", "\n".join(header(f"b2_self_{group}", n, 6, 32000, "1:00", 8) + body) + "\n"


LIVER_PARTS = ["cv_sift:A,cv_sift:B", "elastix:A,elastix:B,valis:A,valis:B", "histoalign:A,histoalign:B,histology_align:A,histology_align:B,palom:A,palom:B",
               "pharaoh:A,pharaoh:B,wsireg:A,wsireg:B,tissuetie:A,tissuetie:B"]


LIVER_SLOW = {"1a": "cv_sift:A", "1b": "cv_sift:B"}


def stage_liver_parts(parts=None):
    out = []
    for k, only in (parts or {str(i): o for i, o in enumerate(LIVER_PARTS, 1)}).items():
        lines = header(f"liver_part{k}", 1, 1, 32000, "10:00", 8)
        lines = [ln.replace(f"[1-1]%1", "") for ln in lines]
        lines += [". $TT/venvs/tt_pkg_936bc65f/bin/activate", "export OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 MKL_NUM_THREADS=8 NUMEXPR_NUM_THREADS=8", f"cd {V7}/code",
                  f"python {V7}/code/v7_section.py --section liver_normal --sections {V7}/code/sections_untouched.tsv --settings {V7}/code/v6_settings.tsv --out {V7}/out_untouched --tag .part{k} --only {only}"]
        out.append((f"liver_part{k}", "\n".join(lines) + "\n"))
    return out


STAGES = {"check_untouched": lambda: stage_check("untouched"), "check_development": lambda: stage_check("development"),
          "check_development_set1": lambda: stage_check("development", 19, "_set1"), "b2_untouched": lambda: stage_b2("untouched"), "b2_self_untouched": lambda: stage_b2_self("untouched")}

if __name__ == "__main__":
    what = sys.argv[1]
    if what == "sections":
        sys.stdout.write(sections_text(sys.argv[2]))
    elif what == "code":
        pass
    elif what in ("liver_parts", "liver_slow"):
        os.makedirs(sys.argv[2], exist_ok=True)
        for name, text in stage_liver_parts(LIVER_SLOW if what == "liver_slow" else None):
            open(f"{sys.argv[2]}/{name}.bsub", "w").write(text)
            print(name)
    else:
        out = sys.argv[2]
        os.makedirs(out, exist_ok=True)
        name, text = STAGES[what]()
        open(f"{out}/{name}.bsub", "w").write(text)
        print(name)
