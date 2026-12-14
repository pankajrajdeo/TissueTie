W = "<work>/LungChat/pt1/W/datasets"
TT = "<work>"
WORK = TT + "/work"
GEO = W + "/GSE250346/raw/xenium_geo"

GSE250346_TRAIN = ["THD0008", "VUHD069", "VUHD095", "VUILD102LA", "VUILD102MA", "VUILD105MA2", "VUILD48LA2", "VUILD78LA", "VUILD78MA", "VUILD91LA", "VUILD91MA"]

ADJACENT = {
    "slide1": {"slide": "GSE297945_20231201_Xen0005123_PedTMA1_B1", "tar": W + "/GSE297945/raw/GSE297945_M-Goliath-B1_slide1_xenium_output.tar.gz"},
    "slide2": {"slide": "GSE297945_20231201_Xen0005297_PedTMA1_A1", "tar": W + "/GSE297945/raw/GSE297945_M-Goliath-A1_slide2_xenium_output.tar.gz"},
}

VISIUM = {
    "S-BSST1410": ["V10T03-279-B1", "V10T03-281-D1", "V19S23-092-A1"],
    "Zenodo-14620362": ["LC1", "LC4", "LC5"],
}


def tasks():
    out = []
    for s in GSE250346_TRAIN:
        out.append(("GSE250346", s))
    for s in ADJACENT:
        out.append(("GSE297945", s))
    for ds, ss in VISIUM.items():
        for s in ss:
            out.append((ds, s))
    return out


def kind(ds):
    return "visium" if ds in VISIUM else "xenium"


def slide_of(ds, s):
    return ADJACENT[s]["slide"] if ds == "GSE297945" else s


def workdir(ds, s):
    return "%s/%s/%s" % (WORK, ds, s)


def transform_path(ds, s):
    return "%s/%s/alignment/%s.json" % (W, ds, s)
