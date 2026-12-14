import sys

list_file, inventory, run_set, tool, setting, start, planted = sys.argv[1:8]
have = set(open(inventory).read().split()) if inventory != "-" else set()
missing = []
for i, line in enumerate(open(list_file).read().splitlines(), 1):
    if not line.strip():
        continue
    ident = line.split()[-1] if run_set.startswith("set3") else line.replace("/", "__")
    if f"{run_set}/{tool}/{setting}/{start}/{planted}/{ident}/result.json" not in have:
        missing.append(i)
runs, lo = [], None
for i in missing:
    if lo is None:
        lo = prev = i
    elif i == prev + 1:
        prev = i
    else:
        runs.append((lo, prev))
        lo = prev = i
if lo is not None:
    runs.append((lo, prev))
print(",".join(f"{a}-{b}" if a != b else str(a) for a, b in runs))
