import argparse
import csv
import hashlib
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import v8_geom as G

ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
RESULTS = os.path.join(ROOT, "results", "validation")
LANDMARKS = os.path.join(ROOT, "local_data", "landmarks")
READERS = ("reader_1", "reader_2")
SKIP_REASONS = ("not_found_in_he", "ambiguous", "out_of_focus", "tissue_damaged_or_missing")
READER_COLUMNS = ["reader", "field_id", "practice", "dapi_x", "dapi_y", "he_x", "he_y", "skip_reason", "seconds", "timestamp"]
MIN_FIELDS = 15
CONFIRM_UM = 3.0
NEAR_LIMIT_UM = 5.0
TISSUE_LIMIT_UM = 28.0
EXPLORER = "explorer"
TT_A = "tissuetie/c936bc65f/A"
TT_B = "tissuetie/c936bc65f/B"
HA_A = "histoalign/default/A"
STRATA = ("fit", "select", "report", "unmeasured")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def readme_hashes(text):
    out = {}
    for r in READERS:
        m = re.search(rf"V8_{r}\.tsv[^0-9A-Za-z]*([0-9a-f]{{64}})", text)
        if m:
            out[r] = m.group(1)
    return out


def check_freeze(readme_path, reader_paths):
    if not os.path.exists(readme_path):
        raise SystemExit(f"refused: {readme_path} does not exist")
    written = readme_hashes(open(readme_path).read())
    for r in READERS:
        p = reader_paths[r]
        if not os.path.exists(p):
            raise SystemExit(f"refused: reader file {p} is missing")
        if r not in written:
            raise SystemExit(f"refused: the SHA-256 of V8_{r}.tsv is not written in {os.path.basename(readme_path)}")
        if sha256_file(p) != written[r]:
            raise SystemExit(f"refused: V8_{r}.tsv does not match the SHA-256 written in {os.path.basename(readme_path)}")


def read_tsv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def load_reader(path, reader, field_ids):
    rows = read_tsv(path)
    if rows and set(READER_COLUMNS) - set(rows[0].keys()):
        raise SystemExit(f"refused: {path} lacks columns {sorted(set(READER_COLUMNS) - set(rows[0].keys()))}")
    out = {}
    for r in rows:
        if r["reader"] != reader:
            raise SystemExit(f"refused: {path} holds a row of {r['reader']}, expected {reader}")
        if r["field_id"] in out:
            raise SystemExit(f"refused: {path} lists {r['field_id']} twice")
        out[r["field_id"]] = r
    missing = sorted(set(field_ids) - set(out))
    extra = sorted(set(out) - set(field_ids))
    if missing or extra:
        raise SystemExit(f"refused: {path} has {len(missing)} fields missing and {len(extra)} unknown")
    bad = []
    for fid, r in out.items():
        sk = r["skip_reason"]
        clicks = [r[k] != "" for k in ("dapi_x", "dapi_y", "he_x", "he_y")]
        if sk:
            if sk not in SKIP_REASONS:
                raise SystemExit(f"refused: {path} has the skip reason {sk!r} for {fid}")
            if any(clicks):
                bad.append(fid)
        elif not all(clicks):
            bad.append(fid)
    if bad:
        raise SystemExit(f"refused: {len(bad)} fields of {path} are neither skipped nor marked in both images")
    return out


def affine_of(row, prefix):
    return np.array([[float(row[f"{prefix}_a11"]), float(row[f"{prefix}_a12"]), float(row[f"{prefix}_tx"])],
                     [float(row[f"{prefix}_a21"]), float(row[f"{prefix}_a22"]), float(row[f"{prefix}_ty"])]])


def clicks_of(row):
    if row["skip_reason"]:
        return None
    return (np.array([float(row["dapi_x"]), float(row["dapi_y"])]), np.array([float(row["he_x"]), float(row["he_y"])]))


def landmark(key_row, row):
    c = clicks_of(row)
    if c is None:
        return None
    dapi_aff, he_aff = affine_of(key_row, "dapi"), affine_of(key_row, "he")
    layer = G.dapi_click_to_layer(dapi_aff, c[0])[0]
    native = G.apply(he_aff, c[1])[0]
    return layer, native, G.he_click_to_image_um(he_aff, float(key_row["he_um_per_px"]), c[1])[0]


def place(pl, target_um, layer_um):
    return pl["p"] + pl["J"] @ (np.asarray(layer_um, float) - np.asarray(target_um, float))


def residual(pl, target_um, layer_um, image_um):
    return place(pl, target_um, layer_um) - np.asarray(image_um, float)


def stats(err):
    err = np.asarray(err, float)
    return float(np.median(err)), float(np.percentile(err, 90))


def classify(n, median, p90):
    if n < MIN_FIELDS:
        return "not_assessable"
    if p90 <= CONFIRM_UM:
        return "landmark_confirmed"
    if median > CONFIRM_UM:
        return "landmark_contradicted"
    return "not_decided"


def reference_class(p90):
    if p90 <= CONFIRM_UM:
        return "within_3"
    if p90 <= TISSUE_LIMIT_UM:
        return "3_to_28"
    return "beyond_28"


def load_placements(path):
    out = {}
    meta = {}
    for r in read_tsv(path):
        out[(r["field_id"], r["label"])] = {"p": np.array([float(r["px_um"]), float(r["py_um"])]),
                                            "J": np.array([[float(r["j11"]), float(r["j12"])], [float(r["j21"]), float(r["j22"])]])}
        meta[r["label"]] = {"tool": r["tool"], "setting": r["setting"], "start": r["start"], "mapping": r["mapping"]}
    return out, meta


def field_landmarks(fields, key, readers):
    out = {}
    for f in fields:
        fid = f["field_id"]
        lm = {r: landmark(key[fid], readers[r][fid]) for r in READERS}
        out[fid] = lm
    return out


def score_fields(fields, lms, placements, labels):
    errors = []
    for f in fields:
        fid = f["field_id"]
        c = np.array([float(f["layer_x_um"]), float(f["layer_y_um"])])
        a, b = lms[fid]["reader_1"], lms[fid]["reader_2"]
        for label in labels:
            pl = placements.get((fid, label))
            if pl is None:
                continue
            r1 = None if a is None else residual(pl, c, a[0], a[2])
            r2 = None if b is None else residual(pl, c, b[0], b[2])
            row = {"field_id": fid, "label": label, "err_reader_1": None if r1 is None else float(np.hypot(*r1)),
                   "err_reader_2": None if r2 is None else float(np.hypot(*r2)), "err_mean": None}
            if r1 is not None and r2 is not None:
                row["err_mean"] = float(np.hypot(*((r1 + r2) / 2.0)))
            errors.append(row)
    return errors


def disagreement(fields, lms, placements):
    out = {}
    for f in fields:
        fid = f["field_id"]
        a, b = lms[fid]["reader_1"], lms[fid]["reader_2"]
        pl = placements.get((fid, EXPLORER))
        if a is None or b is None or pl is None:
            continue
        c = np.array([float(f["layer_x_um"]), float(f["layer_y_um"])])
        r1, r2 = residual(pl, c, a[0], a[2]), residual(pl, c, b[0], b[2])
        out[fid] = {"r1": r1, "r2": r2, "d": float(np.hypot(*(r1 - r2)))}
    return out


def fmt(v, nd=4):
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return ""
    return f"{v:.{nd}f}" if isinstance(v, (float, np.floating)) else str(v)


def write_tsv(path, columns, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(columns)
        for r in rows:
            w.writerow([fmt(r.get(c)) for c in columns])


SECTION_COLUMNS = ["section", "kind", "label", "tool", "setting", "start", "mapping", "n_fields_both", "assessable", "median_um", "p90_um", "median_reader_1_um", "p90_reader_1_um",
                   "median_reader_2_um", "p90_reader_2_um", "landmark_class", "tier", "consensus_eligible", "reference_class", "near_limit", "vendor_p90_um", "vendor_class"]
LANDMARK_COLUMNS = ["field_id", "section", "stratum", "window_id", "status_reader_1", "status_reader_2", "both_marked", "layer_x_um_reader_1", "layer_y_um_reader_1",
                    "he_native_x_reader_1", "he_native_y_reader_1", "layer_x_um_reader_2", "layer_y_um_reader_2", "he_native_x_reader_2", "he_native_y_reader_2",
                    "vendor_residual_x_reader_1_um", "vendor_residual_y_reader_1_um", "vendor_residual_x_reader_2_um", "vendor_residual_y_reader_2_um", "reader_disagreement_um",
                    "seconds_reader_1", "seconds_reader_2"]
ERROR_COLUMNS = ["field_id", "section", "stratum", "label", "err_reader_1_um", "err_reader_2_um", "err_mean_um"]
SUMMARY_COLUMNS = ["outcome", "scope", "item", "numerator", "denominator", "value", "lower", "upper", "note"]


def status_of(row):
    return row["skip_reason"] if row["skip_reason"] else "marked"


def section_table(scored_fields, errors, meta, tiers, vendor_runs):
    by = {}
    for e in errors:
        by.setdefault((scored_fields[e["field_id"]]["section"], e["label"]), []).append(e)
    rows = []
    for (section, label), es in sorted(by.items()):
        both = [e for e in es if e["err_mean"] is not None]
        n = len(both)
        m = meta[label]
        control = "+" in m["start"]
        row = {"section": section, "kind": "control" if control else "placement", "label": label, "tool": m["tool"], "setting": m["setting"], "start": m["start"], "mapping": m["mapping"],
               "n_fields_both": n, "assessable": "yes" if n >= MIN_FIELDS else "no"}
        if n >= MIN_FIELDS:
            row["median_um"], row["p90_um"] = stats([e["err_mean"] for e in both])
            for k in (1, 2):
                v = [e[f"err_reader_{k}"] for e in both]
                row[f"median_reader_{k}_um"], row[f"p90_reader_{k}_um"] = stats(v)
            row["landmark_class"] = classify(n, row["median_um"], row["p90_um"])
            row["reference_class"] = reference_class(row["p90_um"])
            row["near_limit"] = "yes" if CONFIRM_UM < row["p90_um"] <= NEAR_LIMIT_UM else "no"
        else:
            row["landmark_class"] = "not_assessable"
            row["reference_class"] = "not_assessable"
        t = tiers.get((section, m["start"]))
        if m["tool"] == "tissuetie" and t:
            row["tier"] = t["tier"]
            row["consensus_eligible"] = t["eligible"]
        v = vendor_runs.get((section, m["tool"], m["setting"], m["start"]))
        if v and v["p90_um"] != "":
            row["vendor_p90_um"] = float(v["p90_um"])
            row["vendor_class"] = reference_class(float(v["p90_um"]))
        rows.append(row)
    return rows


def pct(num, den):
    return None if den == 0 else num / den


def summarise(section_rows, error_rows, dis, fields, readers, order_sections):
    out = []

    def add(outcome, scope, item, num=None, den=None, value=None, lower=None, upper=None, note=""):
        out.append({"outcome": outcome, "scope": scope, "item": item, "numerator": num, "denominator": den, "value": value, "lower": lower, "upper": upper, "note": note})

    placements = [r for r in section_rows if r["kind"] == "placement"]
    controls = [r for r in section_rows if r["kind"] == "control"]
    ok = lambda r: r["assessable"] == "yes"

    def per_label(rows, label):
        return {r["section"]: r for r in rows if r["label"] == label}

    tt, ex, ha = per_label(placements, TT_A), per_label(placements, EXPLORER), per_label(placements, HA_A)
    for name, d in (("TissueTie start A", tt), ("10x matrix", ex), ("histoalign start A", ha)):
        a = [r for r in d.values() if ok(r)]
        add(1, name, "sections assessable (15 or more fields marked by both readers)", len(a), len(order_sections), pct(len(a), len(order_sections)))
        if a:
            for k in ("median_um", "p90_um"):
                v = [r[k] for r in a]
                add(1, name, f"{k}: median over sections", len(a), len(order_sections), float(np.median(v)), float(min(v)), float(max(v)), "lower and upper are the range over sections")
    for other_name, other in (("10x matrix", ex), ("histoalign start A", ha)):
        pairs = [(tt[s], other[s]) for s in order_sections if s in tt and s in other and ok(tt[s]) and ok(other[s])]
        for k in ("median_um", "p90_um"):
            d = [a[k] - b[k] for a, b in pairs]
            if d:
                add(1, f"TissueTie start A minus {other_name}", f"{k}: paired difference, median over sections", len(d), len(order_sections), float(np.median(d)), float(min(d)), float(max(d)),
                    f"sections where TissueTie is lower: {sum(1 for x in d if x < 0)} of {len(d)}")
    for start, label in (("A", TT_A), ("B", TT_B)):
        d = per_label(placements, label)
        cert = [s for s in order_sections if s in d and d[s].get("tier") == "nucleus_verified"]
        for c in ("landmark_confirmed", "landmark_contradicted", "not_decided", "not_assessable"):
            names = [s for s in cert if d[s]["landmark_class"] == c]
            add(2, f"TissueTie start {start} certificates", c, len(names), len(cert), pct(len(names), len(cert)), note=", ".join(names))
        for s in [s for s in cert if d[s].get("consensus_eligible") == "no"]:
            add(2, f"TissueTie start {start} certificates", f"{s}: not assessable by the Consensus score", 1, 1, None, note=f"landmark class {d[s]['landmark_class']}; n fields {d[s]['n_fields_both']}")
        add(2, f"TissueTie start {start} certificates", "nucleus_verified certificates", len(cert), len(order_sections))
    dv = [v["d"] for v in dis.values()]
    both_n = len(dv)
    nfields = len(fields)
    add(3, "all scored fields", "fields marked by both readers", both_n, nfields, pct(both_n, nfields))
    if dv:
        add(3, "all scored fields", "reader disagreement under the 10x matrix, median and 90th percentile", both_n, nfields, float(np.median(dv)), float(np.percentile(dv, 90)), float(max(dv)),
            "value is the median, lower the 90th percentile, upper the maximum, in um")
    for s in order_sections:
        v = [dis[f["field_id"]]["d"] for f in fields if f["section"] == s and f["field_id"] in dis]
        if len(v) >= MIN_FIELDS:
            add(3, s, "reader disagreement, median and 90th percentile", len(v), sum(1 for f in fields if f["section"] == s), float(np.median(v)), float(np.percentile(v, 90)), float(max(v)))
    for r in READERS:
        sk = [readers[r][f["field_id"]]["skip_reason"] for f in fields]
        add(3, r, "fields skipped", sum(1 for x in sk if x), nfields, pct(sum(1 for x in sk if x), nfields))
        for reason in SKIP_REASONS:
            add(3, r, f"skip reason {reason}", sum(1 for x in sk if x == reason), nfields)
    both_skip = sum(1 for f in fields if readers["reader_1"][f["field_id"]]["skip_reason"] and readers["reader_2"][f["field_id"]]["skip_reason"])
    either_skip = sum(1 for f in fields if readers["reader_1"][f["field_id"]]["skip_reason"] or readers["reader_2"][f["field_id"]]["skip_reason"])
    add(3, "both readers", "fields skipped by both", both_skip, nfields)
    add(3, "both readers", "fields skipped by either", either_skip, nfields)
    sec_of = {f["field_id"]: f for f in fields}
    tt_err = [e for e in error_rows if e["label"] == TT_A and e["err_mean_um"] is not None]
    for st in STRATA:
        v = [e["err_mean_um"] for e in tt_err if e["stratum"] == st]
        per_sec = []
        for s in order_sections:
            w = [e["err_mean_um"] for e in tt_err if e["stratum"] == st and e["section"] == s]
            if len(w) >= 3:
                per_sec.append(float(np.median(w)))
        if v:
            med, p90 = stats(v)
            add(4, f"TissueTie start A, stratum {st}", "pooled fields: median, 90th percentile (descriptive, fields are not independent)", len(v), None, med, p90, float(max(v)),
                "value median, lower the 90th percentile, upper the maximum, in um")
            if per_sec:
                add(4, f"TissueTie start A, stratum {st}", "median over sections of the section median, sections with 3 or more fields", len(per_sec), len(order_sections), float(np.median(per_sec)),
                    float(min(per_sec)), float(max(per_sec)))
        else:
            add(4, f"TissueTie start A, stratum {st}", "no field marked by both readers", 0, 0)
    labels = sorted({r["label"] for r in placements})
    for label in labels:
        d = per_label(placements, label)
        a = [r for r in d.values() if ok(r)]
        p90 = [r["p90_um"] for r in a]
        add(5, label, "sections assessable", len(a), len(order_sections))
        if a:
            add(5, label, "median over sections of the section median and 90th percentile", len(a), len(order_sections), float(np.median([r["median_um"] for r in a])), float(np.median(p90)),
                float(max(p90)), "value median of medians, lower median of 90th percentiles, upper the largest 90th percentile, in um")
            add(5, label, "sections with 90th percentile at most 3 um", sum(1 for x in p90 if x <= CONFIRM_UM), len(a))
            add(5, label, "sections with 90th percentile at most 5 um", sum(1 for x in p90 if x <= NEAR_LIMIT_UM), len(a))
            add(5, label, "sections with 90th percentile above 28 um", sum(1 for x in p90 if x > TISSUE_LIMIT_UM), len(a))
    clabels = sorted({r["label"] for r in controls})
    for label in clabels:
        d = per_label(controls, label)
        a = [r for r in d.values() if ok(r)]
        add(6, label, "sections assessable", len(a), len(order_sections))
        for c in ("landmark_confirmed", "landmark_contradicted", "not_decided"):
            add(6, label, c, sum(1 for r in a if r["landmark_class"] == c), len(a))
        if a:
            add(6, label, "median over sections of the section median and 90th percentile", len(a), len(order_sections), float(np.median([r["median_um"] for r in a])),
                float(np.median([r["p90_um"] for r in a])), float(max(r["p90_um"] for r in a)))
    other = [r for r in placements if ok(r) and r["tool"] not in ("tissuetie", "explorer")]
    for c in ("within_3", "3_to_28", "beyond_28"):
        add(7, "nine other tools, all completed cells", f"landmark reference class {c}", sum(1 for r in other if r["reference_class"] == c), len(other))
    add(7, "nine other tools, all completed cells", "near the limit (3 to 5 um)", sum(1 for r in other if r["near_limit"] == "yes"), len(other))
    cross = {}
    for r in other:
        if r.get("vendor_class"):
            cross[(r["vendor_class"], r["reference_class"])] = cross.get((r["vendor_class"], r["reference_class"]), 0) + 1
    for (v, l), n in sorted(cross.items()):
        add(7, "nine other tools, all completed cells", f"vendor-displacement class {v} relabelled landmark class {l}", n, len(other))
    add(7, "nine other tools, all completed cells", "cells not assessable by landmarks", sum(1 for r in placements if r["assessable"] == "no" and r["tool"] not in ("tissuetie", "explorer")),
        sum(1 for r in placements if r["tool"] not in ("tissuetie", "explorer")))
    return out


def run(paths):
    check_freeze(paths["readme"], paths["readers"])
    fields = read_tsv(paths["fields"])
    scored = [f for f in fields if f["cohort"] != "practice"]
    key = {r["field_id"]: r for r in read_tsv(paths["key"])}
    readers = {r: load_reader(paths["readers"][r], r, [f["field_id"] for f in fields]) for r in READERS}
    placements, meta = load_placements(paths["placements"])
    tiers = {(r["section"], r["start"]): r for r in read_tsv(paths["tiers"])} if os.path.exists(paths["tiers"]) else {}
    vendor_runs = {}
    if os.path.exists(paths["runs"]):
        for r in read_tsv(paths["runs"]):
            if r["status"] == "ok":
                vendor_runs[(r["section"], r["tool_id"], r["setting"], r["start"])] = r
    lms = field_landmarks(scored, key, readers)
    labels = sorted(meta)
    errs = score_fields(scored, lms, placements, labels)
    by_id = {f["field_id"]: f for f in scored}
    error_rows = [{"field_id": e["field_id"], "section": by_id[e["field_id"]]["section"], "stratum": by_id[e["field_id"]]["stratum"], "label": e["label"], "err_reader_1_um": e["err_reader_1"],
                   "err_reader_2_um": e["err_reader_2"], "err_mean_um": e["err_mean"]} for e in errs]
    dis = disagreement(scored, lms, placements)
    sec_rows = section_table(by_id, errs, meta, tiers, vendor_runs)
    order = list(dict.fromkeys(f["section"] for f in scored))
    lrows = []
    for f in scored:
        fid = f["field_id"]
        a, b = lms[fid]["reader_1"], lms[fid]["reader_2"]
        row = {"field_id": fid, "section": f["section"], "stratum": f["stratum"], "window_id": f["window_id"], "status_reader_1": status_of(readers["reader_1"][fid]),
               "status_reader_2": status_of(readers["reader_2"][fid]), "both_marked": "yes" if a is not None and b is not None else "no",
               "seconds_reader_1": readers["reader_1"][fid]["seconds"], "seconds_reader_2": readers["reader_2"][fid]["seconds"]}
        for k, lm in (("1", a), ("2", b)):
            if lm is not None:
                row[f"layer_x_um_reader_{k}"], row[f"layer_y_um_reader_{k}"] = lm[0]
                row[f"he_native_x_reader_{k}"], row[f"he_native_y_reader_{k}"] = lm[1]
        if fid in dis:
            row["vendor_residual_x_reader_1_um"], row["vendor_residual_y_reader_1_um"] = dis[fid]["r1"]
            row["vendor_residual_x_reader_2_um"], row["vendor_residual_y_reader_2_um"] = dis[fid]["r2"]
            row["reader_disagreement_um"] = dis[fid]["d"]
        lrows.append(row)
    summary = summarise(sec_rows, error_rows, dis, scored, readers, order)
    os.makedirs(paths["out"], exist_ok=True)
    write_tsv(os.path.join(paths["out"], "V8_landmarks.tsv"), LANDMARK_COLUMNS, lrows)
    write_tsv(os.path.join(paths["out"], "V8_errors.tsv"), ERROR_COLUMNS, error_rows)
    write_tsv(os.path.join(paths["out"], "V8_sections.tsv"), SECTION_COLUMNS, sec_rows)
    write_tsv(os.path.join(paths["out"], "V8_summary.tsv"), SUMMARY_COLUMNS, summary)
    return {"landmarks": lrows, "errors": error_rows, "sections": sec_rows, "summary": summary}


def default_paths():
    return {"readme": os.path.join(RESULTS, "V8_README.md"), "fields": os.path.join(RESULTS, "V8_fields.tsv"),
            "readers": {r: os.path.join(RESULTS, f"V8_{r}.tsv") for r in READERS}, "key": os.path.join(LANDMARKS, "out", "V8_key.tsv"),
            "placements": os.path.join(LANDMARKS, "out", "V8_placements.tsv"), "tiers": os.path.join(RESULTS, "V6_tiers.tsv"),
            "runs": os.path.join(RESULTS, "V6_sections_runs.tsv"), "out": RESULTS}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--readme")
    ap.add_argument("--fields")
    ap.add_argument("--reader_1")
    ap.add_argument("--reader_2")
    ap.add_argument("--key")
    ap.add_argument("--placements")
    ap.add_argument("--tiers")
    ap.add_argument("--runs")
    ap.add_argument("--out")
    a = ap.parse_args()
    p = default_paths()
    for k in ("readme", "fields", "key", "placements", "tiers", "runs", "out"):
        if getattr(a, k):
            p[k] = getattr(a, k)
    for r in READERS:
        if getattr(a, r):
            p["readers"][r] = getattr(a, r)
    res = run(p)
    print("fields scored", len(res["landmarks"]), "section rows", len(res["sections"]), "summary rows", len(res["summary"]))


if __name__ == "__main__":
    main()
