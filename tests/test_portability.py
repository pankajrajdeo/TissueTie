import subprocess
import sys

PROBE = """
import sys
sys.modules["resource"] = None
sys.modules["fcntl"] = None
from tissuetie import cost
import tissuetie.cli
with cost.stage("probe"):
    pass
[row] = cost.stages()
assert row["stage"] == "probe" and row["calls"] == 1 and row["rss_mb_at_end"] is None, row
print("imported")
"""


def test_the_package_imports_and_times_a_stage_where_the_unix_only_modules_are_missing():
    done = subprocess.run([sys.executable, "-c", PROBE], capture_output=True, text=True)
    assert done.returncode == 0 and "imported" in done.stdout, done.stderr[-800:]
