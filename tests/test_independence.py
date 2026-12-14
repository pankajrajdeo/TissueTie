import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "tissuetie"
NAMES = re.compile(r"lungchat|lungmap|cc" r"hmc|chainlit", re.I)


def test_the_package_imports_nothing_from_lungchat_and_names_no_lab():
    hits = []
    for path in SRC.rglob("*.py"):
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if NAMES.search(line):
                hits.append(f"{path.relative_to(SRC)}:{n}: {line.strip()}")
    assert not hits, hits
