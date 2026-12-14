import glob, hashlib, json, os, sys

R = "<benchmark_archive>"
bad = 0
for p in sorted(glob.glob(f"{R}/.state/matrix_*.json")):
    st = json.load(open(p))
    for k in st["kept"]:
        path = f"{R}/sets/{st['set']}/{k['path']}"
        members = {l.split("\t")[2]: int(l.split("\t")[0]) for l in open(f"{R}/sets/{st['set']}/MEMBERS_binned_outputs.txt").read().splitlines()}
        h = hashlib.sha256()
        with open(path, "rb") as f:
            while True:
                b = f.read(1 << 24)
                if not b:
                    break
                h.update(b)
        ok = os.path.getsize(path) == k["bytes"] == members[k["path"]] and h.hexdigest() == k["sha256"] and open(path, "rb").read(8) == b"\x89HDF\r\n\x1a\n"
        bad += not ok
        print(st["set"], k["path"].split("/")[1], k["bytes"], "OK" if ok else "MISMATCH")
print("failed", bad)
