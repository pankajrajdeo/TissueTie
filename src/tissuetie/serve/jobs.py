import itertools
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import config
from ..inputs import InputError
from ..project import ProjectError, read_project
from ..align import AlignmentRefused
from ..settings import Settings
from ..workflow import align_pair
from .errors import NotFound
from .pairs import now, without_warp

_ids = itertools.count(1)


class Jobs:
    def __init__(self, cache):
        self.cache = cache
        self.items: dict[str, dict] = {}
        self.cancelled: set[str] = set()
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tissuetie-job")

    def submit(self, kind: str, project: str | None, items: list, work) -> dict:
        jid = f"job-{next(_ids)}"
        job = {"id": jid, "kind": kind, "project": project, "state": "queued",
               "progress": {"done": 0, "total": len(items), "step": None, "message": None}, "started_at": None,
               "finished_at": None, "items": [{"section": s, "layer": l} for s, l in items], "error": None}
        with self.lock:
            self.items[jid] = job
        self.pool.submit(self._run, jid, items, work)
        return dict(job)

    def _run(self, jid: str, items: list, work) -> None:
        job = self.items[jid]
        if jid in self.cancelled:
            job.update(state="cancelled", finished_at=now())
            return
        job.update(state="running", started_at=now())
        try:
            for i, (section, layer) in enumerate(items):
                if jid in self.cancelled:
                    job.update(state="cancelled", finished_at=now())
                    return
                job["progress"].update(done=i, step="align",
                                       message=f"Aligning section {i + 1} of {len(items)}: {section}")
                work(section, layer, lambda m: job["progress"].update(step="align", message=str(m)))
            job["progress"].update(done=len(items), step=None, message=None)
            job.update(state="done", finished_at=now())
        except (InputError, ProjectError, AlignmentRefused, ValueError, OSError) as exc:
            job.update(state="failed", finished_at=now(), error=str(exc).splitlines()[0] if str(exc) else "The alignment failed.")
        except Exception:
            traceback.print_exc()
            job.update(state="failed", finished_at=now(), error="The alignment failed unexpectedly; see the server log.")

    def get(self, jid: str) -> dict:
        with self.lock:
            if jid not in self.items:
                raise NotFound(f"There is no job {jid}.")
            return dict(self.items[jid])

    def for_project(self, project: str) -> list[dict]:
        with self.lock:
            return [dict(j) for j in reversed(list(self.items.values())) if j["project"] == project][:20]

    def cancel(self, jid: str) -> dict:
        job = self.get(jid)
        if job["state"] in ("queued", "running"):
            self.cancelled.add(jid)
            if job["state"] == "queued":
                with self.lock:
                    self.items[jid].update(state="cancelled", finished_at=now())
        return self.get(jid)


def settings_for(root: Path) -> tuple[Settings, bool]:
    lim = config.limits(root)
    v = config.values(root)
    elastic = "elastix" in v["methods.components"] and bool(v["methods.allow_warp"])
    return Settings(nucleus_residual_um=lim["nucleus_um"], tissue_residual_um=lim["tissue_um"]), elastic


def affine_only(root: Path, cache, section: str, layer: str, doc: dict) -> None:
    if doc.get("warp") and not config.values(root)["methods.allow_warp"]:
        cache.forget(root)
        without_warp(cache.get(root, section, layer))


def propose_work(root: Path, cache):
    project = read_project(root)

    def work(section: str, layer: str, log) -> None:
        entry = next((p for p in project["pairs"] if (p["section"], p["layer"]) == (section, layer)), None)
        if entry is None:
            raise ValueError(f"the project has no section {section} with layer {layer}")
        settings, elastic = settings_for(root)
        doc = align_pair(root, molecular=entry["molecular"], image=entry["tissue_image"], settings=settings,
                         um_per_px=entry.get("tissue_um_per_px_declared"), reference=entry.get("reference_image"),
                         reference_um_per_px=entry.get("reference_um_per_px_declared"), reference_kind=entry.get("reference_kind"),
                         alignment=entry.get("alignment_file"), platform=entry.get("platform_declared"),
                         unit=entry.get("unit_declared"), pairing=entry.get("pairing_declared"), section=section, layer=layer,
                         subject=entry.get("subject"), group=entry.get("group"),
                         elastic=elastic or (bool(entry.get("elastic")) and config.values(root)["methods.allow_warp"]),
                         seed=entry.get("seed", 0), log=log, why="aligned again from the review app",
                         table=entry.get("table_declared"), scalefactors=entry.get("scalefactors_file"),
                         coordinate_um_per_px=entry.get("coordinate_um_per_px_declared"), bin_size=entry.get("bin_size_declared"))
        (root / "sections" / section / layer / "decision.json").unlink(missing_ok=True)
        cache.forget(root)
        affine_only(root, cache, section, layer, doc)

    return work


def new_project_work(root: Path, sections: list[dict], name: str, cache):
    def work(section: str, layer: str, log) -> None:
        spec = next(s for s in sections if s["_section"] == section)
        mol = spec["_layers"][layer]
        settings, elastic = settings_for(root)
        doc = align_pair(root, molecular=mol, image=spec["tissue_image"], settings=settings, reference=spec.get("reference_image"),
                         alignment=spec.get("alignment_file"), section=section, layer=layer, elastic=elastic, log=log)
        cache.forget(root)
        affine_only(root, cache, section, layer, doc)

    return work
