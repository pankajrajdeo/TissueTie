import os, sys
from math import comb

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eligibility as EL

NUCLEUS_LIMIT_UM = 3.0
TISSUE_LIMIT_UM = 28.0
SECOND_LINE_UM = 5.0
YIELD_FLOOR = 0.70
DEFINITION = (
    "Prespecified on 11 December 2026, before any wheel after 7f2df43 was scored under nuclei-consensus. A section is eligible if the shipped matrix reads at least 15 windows there. "
    "False certification is judged against the tier's own limit: a section tiered nucleus_verified whose independent p90 is over 3 um, or tiered tissue_verified whose independent p90 is over 28 um (a placement with fewer than 15 readable windows counts as over the limit, because nothing confirms it). "
    "Floor: none observed in the final run, pooled over all technologies, with the one-sided exact 95 percent upper bound printed beside the count; the second line applies a 5 um limit to nucleus_verified. "
    "Yield is, of the eligible sections whose independent p90 is at most 3 um, the share tiered nucleus_verified; floor 0.70. "
    "False refusal (tiered pending while the independent p90 is at most 3 um) is reported with no floor."
)


def upper_bound(k, n, alpha=0.05):
    if n == 0:
        return None
    if k == n:
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(80):
        m = (lo + hi) / 2
        cdf = sum(comb(n, i) * m ** i * (1 - m) ** (n - i) for i in range(k + 1))
        if cdf > alpha:
            lo = m
        else:
            hi = m
    return (lo + hi) / 2


def lower_bound(k, n, alpha=0.05):
    if n == 0 or k == 0:
        return 0.0 if n else None
    lo, hi = 0.0, 1.0
    for _ in range(80):
        m = (lo + hi) / 2
        sf = 1 - sum(comb(n, i) * m ** i * (1 - m) ** (n - i) for i in range(k))
        if sf < alpha / 2:
            lo = m
        else:
            hi = m
    return (lo + hi) / 2


def evaluate(sections, ind, shipped, tiers):
    c = {"eligible": 0, "nucleus": 0, "tissue": 0, "false_cert": 0, "false_cert_5": 0, "good3": 0, "yield_num": 0, "pending": 0, "false_refusal": 0, "unread": 0, "false_cert_sections": [], "false_refusal_sections": []}
    for s in sections:
        if not EL.readable(shipped.get(s)):
            continue
        if s not in tiers:
            continue
        c["eligible"] += 1
        r = ind.get(s)
        ok = EL.readable(r)
        p90 = r["p90_um"] if ok else None
        c["unread"] += not ok
        t = tiers[s]
        nv, tv = t == "nucleus_verified", t == "tissue_verified"
        good3 = ok and p90 <= NUCLEUS_LIMIT_UM
        c["nucleus"] += nv
        c["tissue"] += tv
        c["pending"] += t == "pending"
        c["good3"] += good3
        c["yield_num"] += good3 and nv
        bad = (nv and not good3) or (tv and not (ok and p90 <= TISSUE_LIMIT_UM))
        c["false_cert"] += bad
        if bad:
            c["false_cert_sections"].append(s)
        c["false_cert_5"] += nv and not (ok and p90 <= SECOND_LINE_UM)
        refusal = t == "pending" and good3
        c["false_refusal"] += refusal
        if refusal:
            c["false_refusal_sections"].append(s)
    return c


def ci(k, n):
    if n == 0:
        return "-"
    return f"{k}/{n} ({lower_bound(k, n):.2f} to {upper_bound(k, n, 0.025):.2f})"


HEADER = "| row | eligible | nucleus_verified | tissue_verified | false certification, own limits (upper bound of k over certified) | false certification at 5 um (nucleus_verified only) | yield: nucleus_verified over independent p90 at most 3 um (floor 0.70) | false refusal (pending over independent p90 at most 3 um) |"
RULE = "|---|---|---|---|---|---|---|---|"


def row(label, c):
    cert = c["nucleus"] + c["tissue"]
    fc = f"{c['false_cert']}/{cert}" + ("" if cert == 0 else f" (upper {upper_bound(c['false_cert'], cert):.2f})")
    fc5 = f"{c['false_cert_5']}/{c['nucleus']}" + ("" if c["nucleus"] == 0 else f" (upper {upper_bound(c['false_cert_5'], c['nucleus']):.2f})")
    yld = ci(c["yield_num"], c["good3"])
    if c["good3"]:
        yld += " meets floor" if c["yield_num"] / c["good3"] >= YIELD_FLOOR else " below floor"
    fr = ci(c["false_refusal"], c["pending"]) if c["pending"] else "0/0"
    return f"| {label} | {c['eligible']} | {c['nucleus']} | {c['tissue']} | {fc} | {fc5} | {yld} | {fr} |"
