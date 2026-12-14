import argparse
import csv
import hashlib
import os
import re
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import v8_affine as A
import v8_fields as F
import v8_geom as G

ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
RESULTS = os.path.join(ROOT, "results", "validation")
LANDMARKS = os.path.join(ROOT, "local_data", "landmarks")
READERS = ("reader_1", "reader_2")
SKIP_REASONS = ("not_found_in_he", "ambiguous", "out_of_focus", "tissue_damaged_or_missing")
READER_COLUMNS = ["reader", "field_id", "practice", "dapi_x", "dapi_y", "he_x", "he_y", "skip_reason", "seconds", "timestamp"]
MIN_FIELDS = 15
MIN_STRATUM_FIELDS = 3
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
        found = set(re.findall(rf"V8_{r}\.tsv[^0-9A-Za-z]*([0-9a-f]{{64}})", text))
        if len(found) > 1:
            raise SystemExit(f"refused: the README gives two different SHA-256 values for V8_{r}.tsv")
        if found:
            out[r] = found.pop()
    return out


def git_out(directory, *args):
    try:
        r = subprocess.run(["git", "-C", directory, *args], capture_output=True, text=True)
    except OSError:
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def readme_state(path):
    path = os.path.abspath(path)
    directory = os.path.dirname(path)
    if git_out(directory, "rev-parse", "--show-toplevel") is None:
        return "not_in_git", ""
    if git_out(directory, "status", "--porcelain", "--", path):
        raise SystemExit(f"refused: {os.path.basename(path)} with the written hashes is not committed; commit it before scoring")
    commit = git_out(directory, "log", "-1", "--format=%H", "--", path)
    if not commit:
        raise SystemExit(f"refused: {os.path.basename(path)} with the written hashes is not committed; commit it before scoring")
    return "committed", commit


FREEZE_COLUMNS = ["reader", "file", "sha256", "bytes", "readme", "readme_sha256", "readme_state", "readme_commit"]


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
    state, commit = readme_state(readme_path)
    readme_sha = sha256_file(readme_path)
    return [{"reader": r, "file": f"V8_{r}.tsv", "sha256": written[r], "bytes": os.path.getsize(reader_paths[r]), "readme": os.path.basename(readme_path), "readme_sha256": readme_sha,
             "readme_state": state, "readme_commit": commit} for r in READERS]


def verify_unchanged(freeze, reader_paths):
    for row in freeze:
        if sha256_file(reader_paths[row["reader"]]) != row["sha256"]:
            raise SystemExit(f"refused: V8_{row['reader']}.tsv changed while the scoring ran; nothing was written")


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
                   "median_reader_2_um", "p90_reader_2_um", "landmark_class", "tier", "consensus_eligible", "reference_class", "near_limit", "vendor_p90_um", "vendor_class",
                   "analysis", "scored_stage", "n_marked_reader_1", "n_marked_reader_2", "own_median_reader_1_um", "own_p90_reader_1_um", "own_median_reader_2_um", "own_p90_reader_2_um", "n_above_3um"]
LANDMARK_COLUMNS = ["field_id", "section", "stratum", "window_id", "status_reader_1", "status_reader_2", "both_marked", "layer_x_um_reader_1", "layer_y_um_reader_1",
                    "he_native_x_reader_1", "he_native_y_reader_1", "layer_x_um_reader_2", "layer_y_um_reader_2", "he_native_x_reader_2", "he_native_y_reader_2",
                    "vendor_residual_x_reader_1_um", "vendor_residual_y_reader_1_um", "vendor_residual_x_reader_2_um", "vendor_residual_y_reader_2_um", "reader_disagreement_um",
                    "seconds_reader_1", "seconds_reader_2"]
ERROR_COLUMNS = ["field_id", "section", "stratum", "label", "err_reader_1_um", "err_reader_2_um", "err_mean_um"]
SUMMARY_COLUMNS = ["outcome", "scope", "item", "numerator", "denominator", "value", "lower", "upper", "note"]


def status_of(row):
    return row["skip_reason"] if row["skip_reason"] else "marked"


def section_table(scored_fields, errors, meta, tiers, vendor_runs, stages, analysis):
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
               "n_fields_both": n, "assessable": "yes" if n >= MIN_FIELDS else "no", "analysis": analysis, "scored_stage": stages.get((section, label), "")}
        for k in (1, 2):
            own = [e[f"err_reader_{k}"] for e in es if e[f"err_reader_{k}"] is not None]
            row[f"n_marked_reader_{k}"] = len(own)
            if own:
                row[f"own_median_reader_{k}_um"], row[f"own_p90_reader_{k}_um"] = stats(own)
        row["n_above_3um"] = sum(1 for e in both if e["err_mean"] > CONFIRM_UM)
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


READER_COLUMNS_OUT = (["section", "stratum", "quota", "shortfall", "n_offered", "n_marked_reader_1", "n_marked_reader_2", "n_joint", "n_skipped_reader_1", "n_skipped_reader_2", "n_skipped_both",
                       "n_skipped_either"] + [f"skip_{x}_reader_{k}" for k in (1, 2) for x in SKIP_REASONS] + ["disagreement_n", "disagreement_median_um", "disagreement_p90_um", "disagreement_max_um", "evidence"])
STRATA_COLUMNS = ["scope", "section", "stratum", "label", "kind", "tool", "setting", "start", "n_offered", "n_marked_reader_1", "n_marked_reader_2", "n_joint", "n_above_3um", "median_um", "p90_um",
                  "median_reader_1_um", "p90_reader_1_um", "median_reader_2_um", "p90_reader_2_um", "own_median_reader_1_um", "own_p90_reader_1_um", "own_median_reader_2_um", "own_p90_reader_2_um", "evidence"]
MATCHED_COLUMNS = ["section", "tool", "setting", "start", "label", "v7_row_type", "v7_status", "v7_reason", "v7_matrix_source", "v7_displacement_um", "v7_displacement_basis", "v7_displacement_class",
                   "v7_tier", "v8_scored_stage", "v8_affine_source", "scored_vs_v7_p90_um", "scored_vs_v7_max_um", "matched", "exclusion_kind", "exclusion_reason", "n_fields_both", "stored_median_um",
                   "stored_p90_um", "stored_landmark_class", "v7_affine_median_um", "v7_affine_p90_um", "v7_affine_landmark_class", "v7_affine_reference_class"]
STRATIFIED_NOTE = "the pooled landmark distributions are a stratified sample of the sections (up to six targets in each of four window strata), not an area-weighted error rate of a section or of a tool"
MATCHED_ANALYSIS = "v7_stored_affine"
STORED_ANALYSIS = "scored_as_stored"


def mapping_affine(row):
    return np.array([[float(row["a11"]), float(row["a12"]), float(row["tx"])], [float(row["a21"]), float(row["a22"]), float(row["ty"])]])


def load_mappings(path):
    if not os.path.exists(path):
        raise SystemExit(f"refused: the mapping record {path} is missing; v8_extract.py --mappings_only writes it")
    rows = read_tsv(path)
    if rows and set(A.MAPPING_COLUMNS) - set(rows[0].keys()):
        raise SystemExit(f"refused: {path} lacks columns {sorted(set(A.MAPPING_COLUMNS) - set(rows[0].keys()))}")
    return {(r["section"], r["label"]): r for r in rows}


def check_mapping_cover(scored, placements, mappings, path):
    sec_of = {f["field_id"]: f["section"] for f in scored}
    missing = sorted({(sec_of[fid], label) for fid, label in placements if fid in sec_of and (sec_of[fid], label) not in mappings})
    if missing:
        raise SystemExit(f"refused: {len(missing)} section and placement pairs have no mapping record in {path}, the first is {missing[0]}")


def matched_placements(scored, mappings, matched_keys):
    out = {}
    for f in scored:
        c = np.array([float(f["layer_x_um"]), float(f["layer_y_um"])])
        for (section, label) in matched_keys:
            if section != f["section"]:
                continue
            M = mapping_affine(mappings[(section, label)])
            out[(f["field_id"], label)] = {"p": G.apply(M, c)[0], "J": M[:, :2]}
    return out


def v7_label(r):
    return "explorer" if r["tool_id"] == "explorer" else f"{r['tool_id']}/{r['setting']}/{r['start']}"


def matched_cells(v7_rows, mappings, meta, order):
    sections = set(order)
    out = []
    for r in v7_rows:
        if r["section"] not in sections:
            continue
        label = v7_label(r)
        m = mappings.get((r["section"], label))
        row = {"section": r["section"], "tool": r["tool_id"], "setting": r["setting"], "start": r["start"], "label": label, "v7_row_type": r["row_type"], "v7_status": r["status"],
               "v7_reason": r.get("reason", ""), "v7_matrix_source": r.get("matrix_source", ""), "v7_displacement_um": r.get("displacement_um", ""), "v7_displacement_basis": r.get("displacement_basis", ""),
               "v7_displacement_class": r.get("displacement_class", ""), "v7_tier": r.get("tier", ""), "matched": "no"}
        if m is not None:
            row.update(v8_scored_stage=m["scored_stage"], v8_affine_source=m["v7_matrix_source"], scored_vs_v7_p90_um=m["scored_vs_v7_p90_um"], scored_vs_v7_max_um=m["scored_vs_v7_max_um"])
        if r["row_type"] == "reference_not_counted":
            row["exclusion_kind"], row["exclusion_reason"] = "reference_row", "a TissueTie reference row of V7, not a checked placement"
        elif r["status"] != "ok":
            row["exclusion_kind"], row["exclusion_reason"] = f"v7_status:{r['status']}", f"V7 status {r['status']}" + (f": {r['reason']}" if r.get("reason") else "")
        elif m is None or label not in meta:
            row["exclusion_kind"], row["exclusion_reason"] = "no_v8_record", "no V8 placement or mapping record for this cell"
        elif m["v7_status"] != A.EXPRESSIBLE:
            row["exclusion_kind"], row["exclusion_reason"] = m["v7_status"], f"{m['v7_status']}: {m['v7_reason']}"
        elif m["v7_matrix_source"] != r.get("matrix_source", ""):
            row["exclusion_kind"] = "source_differs"
            row["exclusion_reason"] = f"the stored affine source differs between V7 ({r.get('matrix_source', '')}) and the V8 mapping record ({m['v7_matrix_source']})"
        elif m["a11"] == "":
            row["exclusion_kind"], row["exclusion_reason"] = "no_affine", "the mapping record holds no affine"
        else:
            row["matched"] = "yes"
        out.append(row)
    return out


def readers_table(scored, readers, dis, order):
    rows = []
    for section in list(order) + ["all"]:
        for stratum in STRATA + ("all",):
            fl = [f for f in scored if (section == "all" or f["section"] == section) and (stratum == "all" or f["stratum"] == stratum)]
            quota = F.QUOTA * (1 if stratum != "all" else len(STRATA)) * (1 if section != "all" else len(order))
            row = {"section": section, "stratum": stratum, "quota": quota, "shortfall": quota - len(fl), "n_offered": len(fl)}
            skip = {k: [readers[f"reader_{k}"][f["field_id"]]["skip_reason"] for f in fl] for k in (1, 2)}
            for k in (1, 2):
                row[f"n_marked_reader_{k}"] = sum(1 for x in skip[k] if not x)
                row[f"n_skipped_reader_{k}"] = sum(1 for x in skip[k] if x)
                for reason in SKIP_REASONS:
                    row[f"skip_{reason}_reader_{k}"] = sum(1 for x in skip[k] if x == reason)
            row["n_joint"] = sum(1 for a, b in zip(skip[1], skip[2]) if not a and not b)
            row["n_skipped_both"] = sum(1 for a, b in zip(skip[1], skip[2]) if a and b)
            row["n_skipped_either"] = sum(1 for a, b in zip(skip[1], skip[2]) if a or b)
            d = [dis[f["field_id"]]["d"] for f in fl if f["field_id"] in dis]
            row["disagreement_n"] = len(d)
            if d:
                row["disagreement_median_um"], row["disagreement_p90_um"], row["disagreement_max_um"] = float(np.median(d)), float(np.percentile(d, 90)), float(max(d))
            rows.append(row)
    for r in rows:
        if r["section"] == "all":
            continue
        need = MIN_FIELDS if r["stratum"] == "all" else MIN_STRATUM_FIELDS
        r["evidence"] = "ok" if r["n_joint"] >= need else (f"not_assessable: {r['n_joint']} jointly marked, fewer than {need}" if r["stratum"] == "all" else f"gap: {r['n_joint']} jointly marked, fewer than {need}")
    for r in rows:
        if r["section"] != "all":
            continue
        per = [x for x in rows if x["section"] != "all" and x["stratum"] == r["stratum"]]
        short = sum(1 for x in per if not x["evidence"].startswith("ok"))
        r["evidence"] = f"{short} of {len(per)} sections {'not assessable' if r['stratum'] == 'all' else 'with a gap'}"
    return rows


def strata_table(scored, errors, meta, order):
    by_label = {}
    for e in errors:
        by_label.setdefault(e["label"], {})[e["field_id"]] = e
    rows = []
    for label in sorted(meta):
        m = meta[label]
        kind = "control" if "+" in m["start"] else "placement"
        have = by_label.get(label, {})
        for section in list(order) + ["all"]:
            for stratum in STRATA + ("all",):
                fl = [f for f in scored if (section == "all" or f["section"] == section) and (stratum == "all" or f["stratum"] == stratum)]
                es = [have[f["field_id"]] for f in fl if f["field_id"] in have]
                both = [e for e in es if e["err_mean"] is not None]
                row = {"scope": "pooled" if section == "all" else "section", "section": section, "stratum": stratum, "label": label, "kind": kind, "tool": m["tool"], "setting": m["setting"],
                       "start": m["start"], "n_offered": len(fl), "n_joint": len(both), "n_above_3um": sum(1 for e in both if e["err_mean"] > CONFIRM_UM)}
                for k in (1, 2):
                    own = [e[f"err_reader_{k}"] for e in es if e[f"err_reader_{k}"] is not None]
                    row[f"n_marked_reader_{k}"] = len(own)
                    if own:
                        row[f"own_median_reader_{k}_um"], row[f"own_p90_reader_{k}_um"] = stats(own)
                    if both:
                        row[f"median_reader_{k}_um"], row[f"p90_reader_{k}_um"] = stats([e[f"err_reader_{k}"] for e in both])
                if both:
                    row["median_um"], row["p90_um"] = stats([e["err_mean"] for e in both])
                if section == "all":
                    row["evidence"] = "pooled over sections; fields are not independent"
                else:
                    need = MIN_FIELDS if stratum == "all" else MIN_STRATUM_FIELDS
                    row["evidence"] = "ok" if len(both) >= need else (f"not_assessable: fewer than {need}" if stratum == "all" else f"gap: fewer than {need} jointly marked")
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
            add(4, f"TissueTie start A, stratum {st}", "pooled fields: median, 90th percentile (descriptive, fields are not independent; a stratified sample, not an area-weighted error rate)", len(v), None, med, p90, float(max(v)),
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


def summarise_extra(section_rows, matched_rows, links, strata, readers_rows, order):
    out = []

    def add(outcome, scope, item, num=None, den=None, value=None, lower=None, upper=None, note=""):
        out.append({"outcome": outcome, "scope": scope, "item": item, "numerator": num, "denominator": den, "value": value, "lower": lower, "upper": upper, "note": note})

    add("notes", "all placements", "pooled landmark distributions", note=STRATIFIED_NOTE)
    add("notes", "all placements", "mapping scored", note="the main tables score each placement as the comparator scorer reads it, which for a tool with a non-rigid output is its final mapping, "
        "not the stored affine that V7 checked; the matched tables score the V7 stored affine at the same landmarks")
    cells = {}
    for r in section_rows:
        if r["kind"] == "placement":
            cells.setdefault((r["tool"], r["start"]), []).append(r["scored_stage"])
    for (tool, start), stages in sorted(cells.items()):
        for st in sorted(set(stages)):
            add("mapping", f"{tool} start {start}" if start else tool, st, stages.count(st), len(stages), note="the tool's own, possibly non-rigid, final mapping" if st.startswith("final_mapping") else "")
    sec_strata = {(r["section"], r["stratum"], r["label"]): r for r in strata if r["scope"] == "section"}
    for label in (TT_A, TT_B, EXPLORER, HA_A):
        diffs = []
        for s_ in order:
            u, rp = sec_strata.get((s_, "unmeasured", label)), sec_strata.get((s_, "report", label))
            if u and rp and u["n_joint"] >= MIN_STRATUM_FIELDS and rp["n_joint"] >= MIN_STRATUM_FIELDS:
                diffs.append(u["median_um"] - rp["median_um"])
        item = "unmeasured minus report: median over sections of the stratum median difference (sections with 3 or more jointly marked fields in both)"
        if diffs:
            add(4, label, item, len(diffs), len(order), float(np.median(diffs)), float(min(diffs)), float(max(diffs)), f"sections where unmeasured is higher: {sum(1 for d in diffs if d > 0)} of {len(diffs)}")
        else:
            add(4, label, item, 0, len(order))
    for st in STRATA:
        rows = [r for r in readers_rows if r["section"] != "all" and r["stratum"] == st]
        pooled = next(r for r in readers_rows if r["section"] == "all" and r["stratum"] == st)
        add(4, "all placements, field counts", f"stratum {st}: targets offered, jointly marked", pooled["n_joint"], pooled["n_offered"], pct(pooled["n_joint"], pooled["n_offered"]),
            note=f"each reader: {pooled['n_marked_reader_1']} and {pooled['n_marked_reader_2']} marked")
        add(4, "all placements, field counts", f"stratum {st}: sections with fewer than {MIN_STRATUM_FIELDS} jointly marked fields (evidence gap)", sum(1 for r in rows if r["evidence"].startswith("gap")), len(rows),
            note=", ".join(r["section"] for r in rows if r["evidence"].startswith("gap")))
    tools = [l for l in links if l["tool"] not in ("explorer", "tissuetie") and l["v7_row_type"] == "counted"]
    ok = [l for l in tools if l["v7_status"] == "ok"]
    scope = "V7 tool cells"
    add("matched", scope, "V7 tool cells listed", len(tools), None)
    add("matched", scope, "status ok in V7", len(ok), len(tools), pct(len(ok), len(tools)), note="not the assumed total of V7; counted from the V7 table")
    for status in sorted({l["v7_status"] for l in tools if l["v7_status"] != "ok"}):
        add("matched", scope, f"not checked in V7: status {status}", sum(1 for l in tools if l["v7_status"] == status), len(tools))
    done = [l for l in ok if l["matched"] == "yes"]
    add("matched", scope, "matched: the V7 stored affine scored at the landmarks", len(done), len(ok), pct(len(done), len(ok)))
    for kind in sorted({l["exclusion_kind"] for l in ok if l["matched"] == "no"}):
        ex = [l for l in ok if l["matched"] == "no" and l["exclusion_kind"] == kind]
        add("matched", scope, f"excluded: {kind}", len(ex), len(ok), pct(len(ex), len(ok)), note=", ".join(sorted({f"{l['tool']}/{l['start']}" for l in ex})))
    mt = {(r["section"], r["label"]): r for r in matched_rows}
    scope = "matched cells, V7 stored affine at the landmarks"
    assessed = [(l, mt[(l["section"], l["label"])]) for l in done if (l["section"], l["label"]) in mt]
    good = [(l, r) for l, r in assessed if r["assessable"] == "yes"]
    for c in ("within_3", "3_to_28", "beyond_28"):
        add("matched", scope, f"landmark reference class {c}", sum(1 for l, r in good if r["reference_class"] == c), len(assessed))
    add("matched", scope, "not assessable by landmarks", len(assessed) - len(good), len(assessed))
    add("matched", scope, "near the limit (3 to 5 um)", sum(1 for l, r in good if r["near_limit"] == "yes"), len(assessed))
    cross = {}
    for l, r in good:
        k = (l["v7_displacement_class"], r["reference_class"])
        cross[k] = cross.get(k, 0) + 1
    for (v, c), n in sorted(cross.items()):
        add("matched", scope, f"V7 displacement class {v} relabelled landmark class {c}", n, len(good))
    tiered = lambda l: l["v7_tier"] in ("nucleus_verified", "tissue_verified")
    verified = lambda l: l["v7_tier"] == "nucleus_verified"
    for name, pool in [("all matched tools, not independent cells", good)] + [(t, [(l, r) for l, r in good if l["tool"] == t]) for t in sorted({l["tool"] for l, _ in good})]:
        far = [(l, r) for l, r in pool if r["reference_class"] == "beyond_28"]
        over5 = [(l, r) for l, r in pool if r["p90_um"] > NEAR_LIMIT_UM]
        within = [(l, r) for l, r in pool if r["p90_um"] <= CONFIRM_UM]
        add("matched", name, "landmark beyond 28 um that received any V7 tier", sum(1 for l, r in far if tiered(l)), len(far))
        add("matched", name, "landmark p90 above 5 um that received Nucleus-verified in V7", sum(1 for l, r in over5 if verified(l)), len(over5))
        add("matched", name, "landmark p90 at most 3 um that received Nucleus-verified in V7 (yield)", sum(1 for l, r in within if verified(l)), len(within))
    st = {(r["section"], r["label"]): r for r in section_rows}
    both = [(l, r, st[(l["section"], l["label"])]) for l, r in good if (l["section"], l["label"]) in st and st[(l["section"], l["label"])]["assessable"] == "yes"]
    changed = [(l, r, o) for l, r, o in both if r["reference_class"] != o["reference_class"]]
    add("matched", scope, "landmark reference class differs between the V7 stored affine and the mapping scored as stored", len(changed), len(both),
        note=", ".join(sorted({f"{l['tool']}/{l['start']}" for l, r, o in changed})))
    return out


def run(paths):
    freeze = check_freeze(paths["readme"], paths["readers"])
    os.makedirs(paths["out"], exist_ok=True)
    write_tsv(os.path.join(paths["out"], "V8_freeze.tsv"), FREEZE_COLUMNS, freeze)
    fields = read_tsv(paths["fields"])
    scored = [f for f in fields if f["cohort"] != "practice"]
    key = {r["field_id"]: r for r in read_tsv(paths["key"])}
    readers = {r: load_reader(paths["readers"][r], r, [f["field_id"] for f in fields]) for r in READERS}
    placements, meta = load_placements(paths["placements"])
    mappings = load_mappings(paths["mappings"])
    check_mapping_cover(scored, placements, mappings, paths["mappings"])
    if not os.path.exists(paths["v7"]):
        raise SystemExit(f"refused: the V7 table {paths['v7']} is missing")
    v7_rows = read_tsv(paths["v7"])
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

    def error_table(es):
        return [{"field_id": e["field_id"], "section": by_id[e["field_id"]]["section"], "stratum": by_id[e["field_id"]]["stratum"], "label": e["label"], "err_reader_1_um": e["err_reader_1"],
                 "err_reader_2_um": e["err_reader_2"], "err_mean_um": e["err_mean"]} for e in es]

    error_rows = error_table(errs)
    dis = disagreement(scored, lms, placements)
    order = list(dict.fromkeys(f["section"] for f in scored))
    stages = {k: m["scored_stage"] for k, m in mappings.items()}
    sec_rows = section_table(by_id, errs, meta, tiers, vendor_runs, stages, STORED_ANALYSIS)
    links = matched_cells(v7_rows, mappings, meta, order)
    keys = [(l["section"], l["label"]) for l in links if l["matched"] == "yes"]
    placements_m = matched_placements(scored, mappings, keys)
    labels_m = sorted({label for _, label in keys})
    errs_m = score_fields(scored, lms, placements_m, labels_m)
    meta_m = {label: dict(m, mapping=MATCHED_ANALYSIS) for label, m in meta.items()}
    stages_m = {k: mappings[k]["v7_matrix_source"] for k in keys}
    sec_rows_m = section_table(by_id, errs_m, meta_m, tiers, vendor_runs, stages_m, MATCHED_ANALYSIS)
    st = {(r["section"], r["label"]): r for r in sec_rows}
    mt = {(r["section"], r["label"]): r for r in sec_rows_m}
    for l in links:
        k = (l["section"], l["label"])
        if l["matched"] == "yes" and k in mt and k in st:
            l["n_fields_both"] = mt[k]["n_fields_both"]
            l["stored_median_um"], l["stored_p90_um"], l["stored_landmark_class"] = st[k].get("median_um"), st[k].get("p90_um"), st[k]["landmark_class"]
            l["v7_affine_median_um"], l["v7_affine_p90_um"] = mt[k].get("median_um"), mt[k].get("p90_um")
            l["v7_affine_landmark_class"], l["v7_affine_reference_class"] = mt[k]["landmark_class"], mt[k]["reference_class"]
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
    readers_rows = readers_table(scored, readers, dis, order)
    strata = strata_table(scored, errs, meta, order)
    summary = summarise(sec_rows, error_rows, dis, scored, readers, order)
    for r in summary:
        if r["outcome"] == 7 and not r["note"]:
            r["note"] = "mapping as scored by the comparator scorer (a tool's final mapping where it has one); the matched rows score the V7 stored affine"
    summary += summarise_extra(sec_rows, sec_rows_m, links, strata, readers_rows, order)
    verify_unchanged(freeze, paths["readers"])
    out = paths["out"]
    write_tsv(os.path.join(out, "V8_landmarks.tsv"), LANDMARK_COLUMNS, lrows)
    write_tsv(os.path.join(out, "V8_errors.tsv"), ERROR_COLUMNS, error_rows)
    write_tsv(os.path.join(out, "V8_errors_matched.tsv"), ERROR_COLUMNS, error_table(errs_m))
    write_tsv(os.path.join(out, "V8_sections.tsv"), SECTION_COLUMNS, sec_rows)
    write_tsv(os.path.join(out, "V8_sections_matched.tsv"), SECTION_COLUMNS, sec_rows_m)
    write_tsv(os.path.join(out, "V8_matched_cells.tsv"), MATCHED_COLUMNS, links)
    write_tsv(os.path.join(out, "V8_readers.tsv"), READER_COLUMNS_OUT, readers_rows)
    write_tsv(os.path.join(out, "V8_strata.tsv"), STRATA_COLUMNS, strata)
    write_tsv(os.path.join(out, "V8_summary.tsv"), SUMMARY_COLUMNS, summary)
    return {"landmarks": lrows, "errors": error_rows, "sections": sec_rows, "sections_matched": sec_rows_m, "matched_cells": links, "readers": readers_rows, "strata": strata, "summary": summary,
            "freeze": freeze}


def default_paths():
    return {"readme": os.path.join(RESULTS, "V8_README.md"), "fields": os.path.join(RESULTS, "V8_fields.tsv"),
            "readers": {r: os.path.join(RESULTS, f"V8_{r}.tsv") for r in READERS}, "key": os.path.join(LANDMARKS, "out", "V8_key.tsv"),
            "placements": os.path.join(LANDMARKS, "out", "V8_placements.tsv"), "mappings": os.path.join(LANDMARKS, "out", "V8_mappings.tsv"),
            "v7": os.path.join(RESULTS, "V7_cross_check.tsv"), "tiers": os.path.join(RESULTS, "V6_tiers.tsv"),
            "runs": os.path.join(RESULTS, "V6_sections_runs.tsv"), "out": RESULTS}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--readme")
    ap.add_argument("--fields")
    ap.add_argument("--reader_1")
    ap.add_argument("--reader_2")
    ap.add_argument("--key")
    ap.add_argument("--placements")
    ap.add_argument("--mappings")
    ap.add_argument("--v7")
    ap.add_argument("--tiers")
    ap.add_argument("--runs")
    ap.add_argument("--out")
    a = ap.parse_args()
    p = default_paths()
    for k in ("readme", "fields", "key", "placements", "mappings", "v7", "tiers", "runs", "out"):
        if getattr(a, k):
            p[k] = getattr(a, k)
    for r in READERS:
        if getattr(a, r):
            p["readers"][r] = getattr(a, r)
    res = run(p)
    print("fields scored", len(res["landmarks"]), "section rows", len(res["sections"]), "summary rows", len(res["summary"]))


if __name__ == "__main__":
    main()
