def relabel(section, cohort):
    if cohort == "Held-back":
        return "Held-back (Visium HD)" if section.startswith("hd_") else "Seen before freeze"
    return cohort


def relabel_frame(df, section_col="section", cohort_col="cohort"):
    df[cohort_col] = [relabel(s, c) for s, c in zip(df[section_col], df[cohort_col])]
    return df
