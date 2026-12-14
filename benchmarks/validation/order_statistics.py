from math import comb


def median_interval(values, level=0.95):
    x = sorted(float(v) for v in values)
    n = len(x)
    best = None
    for r in range(1, n // 2 + 1):
        coverage = 1.0 - 2.0 * sum(comb(n, i) for i in range(r)) / 2.0 ** n
        if coverage >= level:
            best = (r, coverage)
        else:
            break
    if best is None:
        return None
    r, coverage = best
    return {"n": n, "lower_rank": r, "upper_rank": n + 1 - r, "lower": x[r - 1], "upper": x[n - r], "coverage": coverage}
