import json, sys
A = "<benchmark_archive>/sets"
IDS = {"crc_P1": "Xenium_V1_Human_Colon_Cancer_P1_CRC_Add_on_FFPE", "crc_P2": "Xenium_V1_Human_Colon_Cancer_P2_CRC_Add_on_FFPE", "crc_P5": "Xenium_V1_Human_Colon_Cancer_P5_CRC_Add_on_FFPE"}
for sid, pre in IDS.items():
    for root in ("set1", "set1_w2"):
        p = f"<work>/comparators/work/{root}/{sid}/inputs.json"
        try:
            doc = json.load(open(p))
        except FileNotFoundError:
            continue
        d = f"{A}/{sid}"
        doc["native"] = {"xenium_dir": d, "prefix": pre, "he_native": f"{d}/{pre}_he_image.ome.tif", "he_native_um_per_px": 0.2737768, "dapi_native": f"{d}/morphology_focus_0000.ome.tif", "dapi_native_um_per_px": 0.2125}
        json.dump(doc, open(p, "w"), indent=1)
        print(p)
