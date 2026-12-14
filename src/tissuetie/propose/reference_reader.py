import logging
import re
from pathlib import Path

import numpy as np

from . import readers

NUCLEAR_NAMES = ("dapi", "hoechst", "nuclear", "nuclei", "draq5")


def channel_names(xml: str) -> list[str]:
    return re.findall(r'<Channel\b[^>]*?\bName="([^"]*)"', xml or "")


def nuclear_channel(xml: str, n_channels: int) -> int:
    names = channel_names(xml)
    purposes = re.findall(r'<M K="Purpose">([^<]*)</M>', xml or "")
    for i, p in enumerate(purposes[:n_channels]):
        if p.strip().lower() == "nuclear":
            return i
    for i, name in enumerate(names[:n_channels]):
        if any(k in name.lower() for k in NUCLEAR_NAMES):
            return i
    return 0


def log_scaled(plane: np.ndarray) -> np.ndarray:
    x = np.log1p(plane.astype(np.float32))
    lo = float(np.percentile(x, 50))
    hi = float(np.percentile(x[x > lo], 99.7)) if (x > lo).any() else lo + 1.0
    return (np.clip((x - lo) / max(hi - lo, 1e-6), 0, 1) * 255.0).astype(np.uint8)


LAST_NOTE: str | None = None
_CHANNEL: dict = {}


class _Collect(logging.Filter):
    def __init__(self):
        super().__init__()
        self.messages = []

    def filter(self, record):
        self.messages.append(record.getMessage())
        return False


def read(path, max_side: int = readers.MAX_READ_SIDE) -> tuple[np.ndarray, float]:
    global LAST_NOTE
    LAST_NOTE = None
    _CHANNEL.clear()
    collect = _Collect()
    log = logging.getLogger("tifffile")
    log.addFilter(collect)
    try:
        return _read(path, max_side)
    finally:
        log.removeFilter(collect)
        if _CHANNEL:
            used = f"channel {_CHANNEL['index']}" + (f" ({_CHANNEL['name']})" if _CHANNEL.get("name") else "")
            missing = f"; {len(collect.messages)} channel file(s) it names are absent from the folder and were not needed" \
                if collect.messages else ""
            LAST_NOTE = f"{Path(path).name}: the nuclear image is {used} of the stack{missing}."


def _read(path, max_side: int) -> tuple[np.ndarray, float]:
    """The reference image as uint8 and the reduction. A TIFF whose axes name a channel stack (not interleaved colour) gives
    its nuclear channel on a log scale from the median up, so 3 or 4 channels are never read as RGB or RGBA."""
    path = Path(path)
    if path.suffix.lower() not in (".tif", ".tiff"):
        return readers.read_image(path, max_side)
    import tifffile

    with tifffile.TiffFile(path) as tif:
        series = tif.series[0]
        axes = series.axes
        if "C" not in axes or "S" in axes or not {"Y", "X"} <= set(axes):
            return readers.read_image(path, max_side)
        size = lambda lv: max(lv.shape[lv.axes.index("Y")], lv.shape[lv.axes.index("X")])
        levels = list(series.levels)
        pick = next((lv for lv in levels if size(lv) <= max_side), levels[-1])
        factor = size(levels[0]) / size(pick)
        n_channels = pick.shape[pick.axes.index("C")]
        channel = nuclear_channel(tif.ome_metadata or "", n_channels)
        names = channel_names(tif.ome_metadata or "")
        _CHANNEL.update(index=channel, name=names[channel] if channel < len(names) else None)
        if pick.axes == "CYX" and len(pick.pages) == n_channels:
            plane = pick.pages[channel].asarray()
        else:
            plane = np.take(pick.asarray(), channel, axis=pick.axes.index("C"))
        if plane.ndim != 2:
            return readers.read_image(path, max_side)
    plane, step = readers.downsample(plane, max_side)
    factor *= step
    if plane.dtype == np.uint8:
        return plane, float(factor)
    return log_scaled(plane), float(factor)
