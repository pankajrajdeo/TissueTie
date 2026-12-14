"""Submit the 75 lung rows of the guard to the cluster, one 4-core LSF job per row, at most MAXJOBS at once. Run it from the
sister repository's controller environment (`bmi`); the code folder `calibration/code_<tag>/` must hold `src/` and `sets/lung/`
of the commit under test. Usage: python lung_rows.py TAG (jobs `ttcal_<tag>_<row>`, results in `calibration/results_<tag>`);
summarise with `python lung_rows_table.py <results folder copied with bmi get>`."""
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

B = "<projects>/LungMAP_Histopathology/deploy/cluster/bmi"
R = "<work>/calibration"
S = Path(__file__).parent
TAG = sys.argv[1]
MAXJOBS = 12

TEMPLATE = """#!/bin/bash
#BSUB -J "{name}"
#BSUB -o {R}/logs/{name}.%J.out
#BSUB -e {R}/logs/{name}.%J.err
#BSUB -q normal
#BSUB -n 4
#BSUB -M {mem}
#BSUB -R "rusage[mem={mem}] span[hosts=1]"
#BSUB -W {wall}
. <work>/env/common.sh
. <work>/venvs/tt_pkg_30185ac/bin/activate
export PYTHONPATH={R}/code_{tag}/src
cd {R}/code_{tag}/sets/lung
python run_section.py "{row}" --variant {variant} {extra} --scratch-root <work>/calibration/scratch2 --results-root {R}/results_{tag}
"""


def ssh(cmd):
    return subprocess.run([B, "ssh", cmd], capture_output=True, text=True).stdout


def running():
    out = ssh("bjobs -w 2>/dev/null | grep -c ttcal_" + TAG + "_").replace("\r", "").split()
    nums = [x for x in out if x.isdigit()]
    return int(nums[-1]) if nums else None


for line in (S / "lung_rows.tsv").read_text().splitlines():
    row, mem, wall = line.split("\t")
    variant, extra = ("coordunit", '--extra "--coordinate-um-per-px 1"') if row == "STHELAR/sdata_lung_s3" else ("main", "")
    name = re.sub(r"[/]", "_", f"ttcal_{TAG}_{row}")[:60]
    while True:
        n = running()
        if n is not None and n < MAXJOBS:
            break
        time.sleep(45)
    path = Path(tempfile.gettempdir()) / f"job_{name}.bsub"
    path.write_text(TEMPLATE.format(name=name, R=R, mem=mem, wall=wall, row=row, variant=variant, extra=extra, tag=TAG))
    subprocess.run([B, "put", str(path), f"{R}/code_{TAG}/{name}.bsub"], capture_output=True)
    out = ssh(f"cd {R} && bsub < code_{TAG}/{name}.bsub")
    print(name, re.findall(r"Job <\d+>", out), flush=True)
print("submitted-all", flush=True)
