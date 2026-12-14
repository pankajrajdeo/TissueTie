import os, sys, glob
import numpy as np
import pandas as pd

from order_statistics import median_interval

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
FINAL = f"{ROOT}/results/comparators/final/936bc65f/final_936bc65f_sections.tsv"
PERWIN = f"{ROOT}/results/validation/S1_per_window.tsv"
OUT = f"{ROOT}/results/validation"
LABELS = {"tissuetie_A": "tissuetie/c936bc65f/A", "tissuetie_B": "tissuetie/c936bc65f/B", "histoalign": "histoalign/default/A", "shipped": "10x shipped"}
MIN_RULE = 15


def pool(i, j):
    cx, cy = int(i), int(j)
    if (cx + cy) % 2 == 0:
        return "fit"
    u, v = (cx + cy - 1) // 2, (cx - cy - 1) // 2
    return "select" if ((u + v // 2) % 2) == 0 else "report"


def load():
    w = pd.read_csv(PERWIN, sep="\t")
    w["pool"] = [pool(*map(int, s[1:].split("_"))) for s in w.window_id]
    sec = pd.read_csv(FINAL, sep="\t")
    sec = sec[sec.wheel == "c936bc65f"].copy()
    sec["cohort_short"] = sec.cohort.str.split(" ").str[0].map({"outcome-informed": "Development-seen", "seen": "Seen before freeze", "development": "Development pair"})
    return w, sec


def reads(w, section, key):
    x = w[(w.section == section) & (w.label == LABELS[key])].set_index("window_id")
    return x


def paired(w, section, a, b, pools):
    xa, xb = reads(w, section, a), reads(w, section, b)
    idx = xa.index.intersection(xb.index)
    xa, xb = xa.loc[idx], xb.loc[idx]
    ok = xa["read"].astype(bool) & xb["read"].astype(bool) & xa["pool"].isin(pools)
    d = (xa.vector_um - xb.vector_um)[ok]
    return d.to_numpy()


def stat(d):
    return (len(d), float(np.median(d))) if len(d) else (0, np.nan)


def s1a(w, sec):
    rows = []
    sub = {"all windows": ("fit", "select", "report"), "outside the fit pool (select + report)": ("select", "report"), "report pool only": ("report",)}
    for start, ta in (("A", "tissuetie_A"), ("B", "tissuetie_B")):
        s = sec[sec.start == start]
        for _, r in s.iterrows():
            if not (r.shipped_windows_read >= MIN_RULE):
                continue
            for ref, rk in (("histoalign", "histoalign"), ("10x matrix", "shipped")):
                for sn, pools in sub.items():
                    d = paired(w, r.section, ta, rk, pools)
                    n, m = stat(d)
                    rows.append(dict(level="section", cohort=r.cohort_short, start=start, section=r.section, reference=ref, window_set=sn, n_windows=n, median_diff_um=m))
    sec_df = pd.DataFrame(rows)
    out = []
    for (coh, start, ref, sn), g in sec_df.groupby(["cohort", "start", "reference", "window_set"], sort=False):
        g = g[g.n_windows > 0]
        out.append(dict(level="cohort", cohort=coh, start=start, section="", reference=ref, window_set=sn, n_windows=int(g.n_windows.sum()), median_diff_um=float(g.median_diff_um.median()) if len(g) else np.nan,
                        n_sections_with_windows=int(len(g)), n_sections_with_15_or_more=int((g.n_windows >= MIN_RULE).sum()), median_of_sections_with_15_or_more=float(g[g.n_windows >= MIN_RULE].median_diff_um.median()) if (g.n_windows >= MIN_RULE).any() else np.nan))
    sec_df["n_sections_with_windows"] = ""
    pc = []
    for _, r in sec[sec.start == "A"].iterrows():
        xs, xt = reads(w, r.section, "shipped"), reads(w, r.section, "tissuetie_A")
        for pn in ("fit", "select", "report"):
            pc.append(dict(level="pool_counts", cohort=r.cohort_short, start="A", section=r.section, reference="", window_set=pn, n_windows=int((xs.pool == pn).sum()),
                           n_read_by_10x_matrix=int(((xs.pool == pn) & xs["read"].astype(bool)).sum()), n_read_by_tissuetie=int(((xt.pool == pn) & xt["read"].astype(bool)).sum())))
    return pd.concat([sec_df, pd.DataFrame(out), pd.DataFrame(pc)], ignore_index=True)


def s1c(a):
    sec = a[a.level == "section"]
    rows = []
    for (coh, start, ref, sn), g in sec.groupby(["cohort", "start", "reference", "window_set"], sort=False):
        g = g[g.n_windows > 0]
        iv = median_interval(g.median_diff_um)
        rows.append(dict(cohort=coh, start=start, reference=ref, window_set=sn, n_sections=int(len(g)), median_of_section_medians_um=float(g.median_diff_um.median()) if len(g) else np.nan,
                         lower_um=iv["lower"] if iv else np.nan, upper_um=iv["upper"] if iv else np.nan, lower_rank=iv["lower_rank"] if iv else "", upper_rank=iv["upper_rank"] if iv else "",
                         achieved_coverage=round(iv["coverage"], 4) if iv else "", note="" if iv else "fewer than 6 sections: no interval from order statistics reaches 95 percent coverage"))
    return pd.DataFrame(rows)


def s1b(w, sec):
    rows = []
    for t in (5, 10, 15, 20):
        for start, ta in (("A", "tissuetie_A"), ("B", "tissuetie_B")):
            s = sec[sec.start == start]
            per = []
            for _, r in s.iterrows():
                xt = reads(w, r.section, ta)
                if len(xt) == 0:
                    continue
                v = xt.vector_um[xt["read"].astype(bool)]
                n_tt = int(len(v))
                p90 = float(np.percentile(v, 90)) if n_tt else np.nan
                xs = reads(w, r.section, "shipped")
                n_sh = int(xs["read"].sum())
                eligible = n_sh >= t
                assessable = eligible and n_tt >= t
                per.append(dict(section=r.section, cohort=r.cohort_short, tier=r.tier, eligible=eligible, shipped_read=n_sh, tt_read=n_tt, p90=p90, assessable=assessable))
            per = pd.DataFrame(per)
            for coh in ("Development-seen", "Seen before freeze", "Development pair", "Pooled Development-seen + Seen before freeze"):
                p = per[per.cohort.isin(["Development-seen", "Seen before freeze"])] if coh.startswith("Pooled") else per[per.cohort == coh]
                diffs = {}
                for ref, rk in (("histoalign", "histoalign"), ("10x matrix", "shipped")):
                    meds = []
                    for _, r in p[p.eligible].iterrows():
                        d = paired(w, r.section, ta, rk, ("fit", "select", "report"))
                        if len(d) >= t:
                            meds.append(float(np.median(d)))
                    diffs[ref] = (len(meds), float(np.median(meds)) if meds else np.nan)
                cert = p[p.tier == "nucleus_verified"]
                conf = cert[cert.assessable & (cert.p90 <= 3.0)]
                notc = cert[cert.assessable & ~(cert.p90 <= 3.0)]
                na = cert[~cert.assessable]
                rows.append(dict(min_windows_read=t, rule_used=(t == MIN_RULE), start=start, cohort=coh, sections_in_cohort=len(p), eligible_sections=int(p.eligible.sum()),
                                 eligible_list=",".join(p[p.eligible].section), not_eligible_list=",".join(p[~p.eligible].section),
                                 paired_n_vs_histoalign=diffs["histoalign"][0], paired_median_vs_histoalign_um=diffs["histoalign"][1],
                                 paired_n_vs_10x_matrix=diffs["10x matrix"][0], paired_median_vs_10x_matrix_um=diffs["10x matrix"][1],
                                 certified_nucleus_verified=len(cert), certified_confirmed_within_3um=len(conf), certified_not_confirmed=len(notc), certified_no_assessable_consensus_score=len(na),
                                 no_assessable_because_ineligible=int((~cert.eligible).sum()), no_assessable_because_tissuetie_unread=int((cert.eligible & ~cert.assessable).sum()),
                                 not_confirmed_list=",".join(notc.section), no_assessable_list=",".join(na.section),
                                 tissue_verified_sections=int((p.tier == "tissue_verified").sum())))
    return pd.DataFrame(rows)


if __name__ == "__main__":
    w, sec = load()
    a = s1a(w, sec)
    a.to_csv(f"{OUT}/S1_consensus_outside_fit.tsv", sep="\t", index=False, float_format="%.4f")
    s1c(a).to_csv(f"{OUT}/S1_paired_intervals.tsv", sep="\t", index=False, float_format="%.4f")
    b = s1b(w, sec)
    b.to_csv(f"{OUT}/S1_eligibility_sensitivity.tsv", sep="\t", index=False, float_format="%.4f")
    print(a[a.level == "cohort"].to_string())
    print(b[["min_windows_read", "start", "cohort", "eligible_sections", "paired_n_vs_histoalign", "paired_median_vs_histoalign_um", "paired_median_vs_10x_matrix_um", "certified_nucleus_verified", "certified_confirmed_within_3um", "certified_not_confirmed", "certified_no_assessable_consensus_score"]].to_string())
