def align_line(doc: dict) -> str:
    shown = "not measured" if doc["residual_um"] is None else f"{doc['residual_um']} um on tissue the fit did not see"
    return f"{doc['section']}/{doc['layer']}: {doc['tier']}, {shown}, {doc['status'].replace('_', ' ')}"


def align_details(doc: dict) -> list[str]:
    out = [doc["reason"]] if doc.get("reason") else []
    below = doc["residual_um"] is not None and doc["residual_um"] <= doc["limits"]["tissue_um"]
    out += [r["text"] for r in doc["reasons"] if not (r["code"] == "pending" and below)]
    return out


def check_line(r: dict) -> str:
    shown = "not measured" if r["residual_um"] is None else \
        f"{r['residual_um']:.2f} um on tissue the transform was not fitted to ({r['n']} {r['basis']})"
    return (f"{r['section']}/{r['layer']}: {r['tier']}, {shown}; limits {r['limits']['nucleus_um']:g} um for cells and "
            f"{r['limits']['tissue_um']:g} um for tissue; transform: {r['transform']}")


def check_details(r: dict) -> list[str]:
    out = []
    if r.get("independence") == "unknown":
        out.append("whether this record was fitted on the windows that measure it is not recorded, so the figure may be too good "
                   "and independence is unknown")
    elif r.get("independence") == "report_only":
        out.append("the record was fitted by TissueTie: only the windows it was not fitted or selected on were read")
    return out + list(r["notes"])
