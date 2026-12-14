import json, os, sys, time
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import sections as S
import windows as Wn
import detectors as D


def run(ds, s, names, n_per_parity):
    wd = S.workdir(ds, s)
    os.makedirs(wd + "/det", exist_ok=True)
    win = Wn.select(ds, s, n_per_parity)
    base = win["base_um_per_px"]
    sl = C.open_slide(ds, s)
    imgs = [C.read_window(sl, w["x0"], w["y0"], w["size_px"], w["size_px"]) for w in win["windows"]]
    for name in names:
        out = wd + "/det/%s.npz" % name
        if os.path.exists(out):
            continue
        fn = D.REGISTRY[name]
        wid, xy_all, area_all, secs = [], [], [], []
        try:
            fn(imgs[0][:512, :512], base)
            import torch
            if torch.cuda.is_available():
                torch.cuda.reset_peak_memory_stats()
        except Exception as e:
            print("warmup", name, repr(e)[:200], flush=True)
        t_all = time.time()
        for k, (w, im) in enumerate(zip(win["windows"], imgs)):
            t0 = time.time()
            xy, area = fn(im, base)
            secs.append(time.time() - t0)
            xy_um = (xy + np.array([w["x0"], w["y0"]])) * base
            wid.append(np.full(len(xy), k))
            xy_all.append(xy_um)
            area_all.append(area)
        try:
            import torch
            peak = torch.cuda.max_memory_allocated() / 2 ** 20 if torch.cuda.is_available() else None
        except Exception:
            peak = None
        np.savez(out, win=np.concatenate(wid), xy_um=np.concatenate(xy_all), area_um2=np.concatenate(area_all), seconds=np.array(secs))
        json.dump({"dataset": ds, "section": s, "detector": name, "n_windows": len(imgs), "n_detections": int(sum(len(x) for x in xy_all)), "seconds_per_window_median": float(np.median(secs)),
                   "seconds_total": time.time() - t_all, "peak_torch_gpu_mb": peak}, open(wd + "/det/%s.json" % name, "w"))
        print(ds, s, name, "n", sum(len(x) for x in xy_all), "s/win", round(float(np.median(secs)), 2), flush=True)


if __name__ == "__main__":
    ds, s, names = sys.argv[1], sys.argv[2], sys.argv[3].split(",")
    run(ds, s, names, int(os.environ.get("TT_WINDOWS_PER_PARITY", "8")))
