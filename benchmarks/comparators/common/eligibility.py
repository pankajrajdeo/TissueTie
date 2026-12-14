import statistics

MIN_WINDOWS = 15
SENSITIVITY = (1, 15, 30)


def readable(row, t=MIN_WINDOWS):
    return row is not None and row.get("p50_um") is not None and (row.get("n_read") or 0) >= t


def common_sections(rows, labels, sections, t=MIN_WINDOWS):
    return [s for s in sections if all(readable(rows.get((s, l)), t) for l in labels)]


def medians(rows, labels, sections, t=MIN_WINDOWS):
    keep = common_sections(rows, labels, sections, t)
    out = {}
    for l in labels:
        p50 = [rows[(s, l)]["p50_um"] for s in keep]
        p90 = [rows[(s, l)]["p90_um"] for s in keep]
        out[l] = (statistics.median(p50) if p50 else None, statistics.median(p90) if p90 else None)
    return keep, out


def sensitivity_lines(rows, labels, sections, names=None):
    lines = []
    for t in SENSITIVITY:
        keep, m = medians(rows, labels, sections, t)
        tag = " (the rule)" if t == MIN_WINDOWS else ""
        cells = " | ".join("-" if m[l][0] is None else f"{m[l][0]:.2f} / {m[l][1]:.2f}" for l in labels)
        lines.append(f"at least {t} readable windows for every placement compared{tag}: n={len(keep)} | {cells}")
    return lines
