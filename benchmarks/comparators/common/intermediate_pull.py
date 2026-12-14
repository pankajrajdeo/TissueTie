import json, os, sys, glob, re
SETTING, RS = (sys.argv[2], sys.argv[3]) if len(sys.argv) > 3 else ("c3f91bec", "xenint3")
CMP = "<work>/comparators/work/runs"
SECTIONS = ["crc_P1", "crc_P2", "crc_P5"] + [l.strip().replace("xen ", "") for l in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lists", "xen1.txt")) if l.strip()]
def locate(setting, start, sec):
    sets = (RS + "S",) if sec.startswith("crc_P") else ((RS + "A",) if start == "A" else (RS + "B",))
    for rs in sets:
        d = f"{CMP}/{rs}/tissuetie/{setting}/{start}/none/{sec}"
        if os.path.exists(d + "/result.json"):
            return d
    return None
def find_reads(me):
    hits = {}

    def walk(o, path):
        if isinstance(o, dict):
            for k, v in o.items():
                kk = f"{path}.{k}" if path else k
                if isinstance(k, str) and ("read" in k.lower() and ("method" in k.lower() or "rung" in k.lower() or "by_" in k.lower())):
                    hits[kk] = v
                walk(v, kk)
        elif isinstance(o, list):
            for i, v in enumerate(o[:50]):
                walk(v, f"{path}[{i}]")
    walk(me, "")
    return hits or None


out = []
for sec in SECTIONS:
    for start in ("A", "B"):
        d = locate(SETTING, start, sec)
        row = {"section": sec, "start": start}
        if d is None:
            row["status"] = "not run"
            out.append(row)
            continue
        r = json.load(open(d + "/result.json"))
        row.update({k: r.get(k) for k in ("status", "wall_s", "peak_rss_mb", "median_um", "p90_um", "error", "start_p90_um")})
        notes = r.get("notes", "") or ""
        m = re.search(r"([\d.]+) um on tissue the fit did not see", notes)
        row["own_error_um"] = float(m.group(1)) if m else None
        row["tier"] = r.get("tier")
        ms = glob.glob(d + "/project/sections/*/layer/measurement.json")
        if ms:
            me = json.load(open(ms[0]))
            s = me.get("search") or {}
            row["tier"] = me.get("tier") or row["tier"]
            row["choice_rule"] = s.get("choice_rule")
            sa = s.get("supplied_set_aside")
            row["set_aside_cause"] = sa.get("cause") if sa else None
            row["set_aside_reason"] = sa.get("reason") if sa else None
            row["start_tier"] = s.get("start_tier")
            row["chosen"] = s.get("chosen")
            row["reason"] = me.get("reason")
            row["proposer"] = me.get("proposer")
            row["needs_review"] = me.get("needs_review")
            row["n_read_by_method"] = find_reads(me)
        out.append(row)
json.dump(out, open(sys.argv[1], "w"), indent=1)
print(len(out), "rows")
