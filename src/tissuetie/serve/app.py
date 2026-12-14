import hmac
import io
import secrets
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import quote, unquote

from fastapi import FastAPI, Request
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response

from .. import config
from ..project import ExportRefused, ProjectError, export as export_project, read_project
from . import jobs as jobs_module
from . import imports, pairs, projects
from .errors import ApiError, Conflict, Invalid, NotFound, Refused

COOKIE = "tissuetie_token"
HEADER = "x-tissuetie-token"
EXPORT_TYPES = {"json": "application/json", "csv": "text/csv", "tsv": "text/tab-separated-values"}
UNUSED_SETTING = "methods.proposers"


def _without_proposers(table: dict) -> dict:
    return {k: v for k, v in table.items() if k != UNUSED_SETTING}


def _error(status: int, code: str, message: str, fields: dict | None = None) -> JSONResponse:
    body = {"code": code, "message": message}
    if fields:
        body["fields"] = fields
    return JSONResponse({"error": body}, status_code=status, headers={"Cache-Control": "no-store"})


def _hosts(port: int) -> set[str]:
    return {f"127.0.0.1:{port}", f"localhost:{port}"}


def create_app(*, token: str | None = None, port: int = 0, static: Path | None = None) -> FastAPI:
    token = token or secrets.token_urlsafe(24)
    app = FastAPI(title="tissuetie", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.token = token
    cache = pairs.Cache()
    jobs = jobs_module.Jobs(cache)
    app.state.jobs, app.state.cache = jobs, cache
    allowed = _hosts(port)

    def origin_ok(request: Request) -> bool:
        origin = request.headers.get("origin")
        if origin is None:
            return True
        host = origin.split("://", 1)[-1]
        return host in allowed

    @app.middleware("http")
    async def gate(request: Request, call_next):
        if port and request.headers.get("host", "") not in allowed:
            return _error(403, "refused", "This server answers only on its own loopback address.")
        if not origin_ok(request):
            return _error(403, "refused", "This request came from another site.")
        path = request.url.path
        if path.startswith("/t/"):
            return await call_next(request)
        given = request.cookies.get(COOKIE) or request.headers.get(HEADER) or ""
        if not hmac.compare_digest(given.encode(), token.encode()):
            return _error(403, "refused", "Open the address `tissuetie serve` printed, which carries the access token.")
        return await call_next(request)

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError):
        return _error(exc.status, exc.code, exc.message, exc.fields)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        if exc.status_code == 404:
            return _error(404, "not_found", "There is no such route.")
        if exc.status_code == 405:
            return _error(405, "invalid", "That route does not take this method.")
        return _error(exc.status_code, "failed", str(exc.detail))

    @app.exception_handler(config.ConfigError)
    async def config_error(request: Request, exc: config.ConfigError):
        return _error(400, "invalid", "Some settings are not valid.", exc.fields)

    @app.exception_handler(ProjectError)
    async def project_error(request: Request, exc: ProjectError):
        return _error(400, "invalid", str(exc))

    @app.get("/t/{given}")
    @app.get("/t/{given}/")
    def enter(given: str):
        if not hmac.compare_digest(given.encode(), token.encode()):
            return _error(403, "refused", "That access token is not the one this server printed.")
        resp = RedirectResponse("/", status_code=303)
        resp.set_cookie(COOKIE, token, httponly=True, samesite="strict", path="/")
        return resp

    def root_of(p: str) -> Path:
        return projects.find(unquote(p))

    def pair_of(p: str, s: str, l: str) -> pairs.Pair:
        return cache.get(root_of(p), unquote(s), unquote(l))

    def base(p: str) -> str:
        return f"/api/projects/{p}"

    def points_of(request_items) -> list:
        return [(i["section"], i["layer"]) for i in request_items or []]

    @app.get("/api/server")
    def server():
        return projects.server_info()

    @app.get("/api/projects")
    def project_list():
        out = []
        for p in projects.registered():
            try:
                out.append(projects.info(Path(p)))
            except (ProjectError, ValueError, KeyError, OSError):
                continue
        return {"projects": out}

    @app.get("/api/projects/{p}")
    def project_one(p: str):
        return projects.info(root_of(p))

    @app.post("/api/projects/open")
    async def project_open(request: Request):
        body = await request.json()
        if not isinstance(body.get("path"), str) or not body["path"]:
            raise Invalid("A project folder is needed.", {"path": "needs a folder"})
        return projects.open_project(body["path"])

    @app.post("/api/projects/inspect")
    async def project_inspect(request: Request):
        return projects.inspect(await request.json())

    @app.post("/api/projects")
    async def project_new(request: Request):
        body = await request.json()
        name, folder, sections = body.get("name"), body.get("folder"), body.get("sections")
        fields = {}
        if not isinstance(name, str) or not name.strip():
            fields["name"] = "needs a name"
        if not isinstance(folder, str) or not folder.strip():
            fields["folder"] = "needs a folder"
        if not isinstance(sections, list) or not sections:
            fields["sections"] = "needs at least one section"
        if fields:
            raise Invalid("The project is missing something.", fields)
        root = Path(folder).expanduser()
        if (root / "project.json").is_file():
            raise Conflict(f"{root} already holds a project; open it instead.")
        specs, items = [], []
        for i, s in enumerate(sections):
            image = s.get("tissue_image")
            mols = s.get("molecular") or []
            if not image or not mols:
                raise Invalid(f"Section {i + 1} needs a tissue image and molecular data.", {"sections": f"section {i + 1} is incomplete"})
            sid = pairs.slug(s.get("name") or Path(image).stem)
            layers = {}
            for m in mols:
                from ..inputs import detect

                lid = "layer"
                try:
                    lid = detect(Path(m))
                except Exception:
                    lid = "layer"
                while lid in layers:
                    lid += "_2"
                layers[lid] = m
            if len(mols) == 1:
                layers = {"layer": mols[0]}
            specs.append({**s, "_section": sid, "_layers": layers})
            items += [(sid, lid) for lid in layers]
        import json

        try:
            root.mkdir(parents=True, exist_ok=True)
            (root / "project.json").write_text(json.dumps(
                {"name": name.strip(), "created_at": pairs.now(), "pairs": [], "display_images": True}, indent=1))
        except OSError as exc:
            raise Invalid(f"The project folder {root} cannot be made ({exc.strerror or exc}). Choose a folder you can write to.",
                          {"folder": "cannot be written"}) from None
        projects.register(root)
        work = jobs_module.new_project_work(root, specs, name, cache)
        job = jobs.submit("align_new", pairs.project_id(root), items, work)
        return {"project": projects.info(root), "job": job}

    @app.get("/api/files")
    def files(path: str = ""):
        return projects.listing(path or None)

    @app.get("/api/projects/{p}/sections")
    def sections(p: str):
        root = root_of(p)
        project = read_project(root)
        display = bool(project.get("display_images", True))
        rows = []
        for e in project["pairs"]:
            try:
                rows.append(pairs.row(cache.get(root, e["section"], e["layer"]), project, display, base(p)))
            except NotFound:
                continue
        return {"project": p, "rows": rows, "limits": config.limits(root)}

    @app.get("/api/projects/{p}/sections/{s}/{l}")
    def section(p: str, s: str, l: str):
        pair = pair_of(p, s, l)
        return pairs.detail(pair, read_project(pair.root), base(p))

    @app.post("/api/projects/{p}/sections/{s}/{l}/preview")
    async def preview(p: str, s: str, l: str, request: Request):
        pair = pair_of(p, s, l)
        body = await request.json()
        return pairs.measurement(pair, pairs.correction_of(body.get("correction")))[0]

    @app.post("/api/projects/{p}/sections/{s}/{l}/save")
    async def save(p: str, s: str, l: str, request: Request):
        pair = pair_of(p, s, l)
        body = await request.json()
        meas, _ = pairs.save(pair, pairs.correction_of(body.get("correction")), bool(body.get("replace_warp")), pairs.user_name(),
                                 body.get("why") if isinstance(body.get("why"), str) else None)
        project = read_project(pair.root)
        return {"row": pairs.row(pair, project, pair.display(), base(p)), "measurement": meas}

    @app.post("/api/projects/{p}/sections/{s}/{l}/decision")
    async def decision(p: str, s: str, l: str, request: Request):
        pair = pair_of(p, s, l)
        body = await request.json()
        note = body.get("note")
        pairs.record_decision(pair, body.get("decision"), note if isinstance(note, str) else None, pairs.user_name())
        return {"row": pairs.row(pair, read_project(pair.root), pair.display(), base(p))}

    @app.get("/api/projects/{p}/sections/{s}/{l}/tiles/tissue/{z}/{x}/{y}.jpg")
    def tissue_tile(p: str, s: str, l: str, z: int, x: int, y: int):
        return Response(pairs.tissue_tile(pair_of(p, s, l), z, x, y), media_type="image/jpeg",
                        headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/projects/{p}/sections/{s}/{l}/tiles/reference/{z}/{x}/{y}.jpg")
    def reference_tile(p: str, s: str, l: str, z: int, x: int, y: int):
        pair = pair_of(p, s, l)
        with pair.lock:
            data = pairs.reference_tile(pair, z, x, y)
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/projects/{p}/sections/{s}/{l}/thumbnail.jpg")
    def thumbnail(p: str, s: str, l: str):
        pair = pair_of(p, s, l)
        with pair.lock:
            data = pairs.thumbnail(pair)
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/projects/{p}/sections/{s}/{l}/picture.png")
    def picture(p: str, s: str, l: str):
        pair = pair_of(p, s, l)
        path = pair.folder / "picture.png"
        if not path.is_file():
            raise NotFound("The automatic step made no picture for this section.")
        return FileResponse(path, media_type="image/png")

    @app.get("/api/projects/{p}/sections/{s}/{l}/points")
    def points(p: str, s: str, l: str, frame: str = "stored", m: str | None = None):
        pair = pair_of(p, s, l)
        with pair.lock:
            data, headers = pairs.points_buffer(pair, frame, pairs.parse_matrix_param(m))
        return Response(data, media_type="application/octet-stream", headers={**headers, "Cache-Control": "no-store"})

    @app.get("/api/projects/{p}/sections/{s}/{l}/residual_map")
    def residual_map(p: str, s: str, l: str):
        return pairs.residual_map(pair_of(p, s, l))

    @app.post("/api/projects/{p}/sections/{s}/{l}/import")
    async def import_transform(p: str, s: str, l: str, request: Request):
        pair = pair_of(p, s, l)
        body = await request.json()
        fmt, text = body.get("format"), body.get("text")
        if fmt not in imports.FORMATS or not isinstance(text, str):
            raise Invalid(f"An import is one of {', '.join(imports.FORMATS)} with the text of the file.",
                          {"format": "not an import format"})
        correction = imports.correction_of(pair, fmt, text)
        with pair.lock:
            meas, _ = pairs.measurement(pair, correction)
        return {"format": fmt, "matrix": meas["matrix"], "measurement": meas}

    @app.post("/api/projects/{p}/propose")
    async def propose(p: str, request: Request):
        root = root_of(p)
        body = await request.json()
        items = points_of(body.get("items"))
        if not items:
            raise Invalid("Choose at least one section to align again.", {"items": "needs at least one section"})
        known = {(e["section"], e["layer"]) for e in read_project(root)["pairs"]}
        missing = [i for i in items if i not in known]
        if missing:
            raise NotFound(f"The project has no section {missing[0][0]} with layer {missing[0][1]}.")
        if body.get("proposers") is not None:
            raise Invalid("Aligning again takes sections only; the ways of finding an alignment are not chosen per run.",
                          {"proposers": "not taken"})
        return jobs.submit("propose", p, items, jobs_module.propose_work(root, cache))

    @app.get("/api/jobs/{jid}")
    def job_one(jid: str):
        return jobs.get(jid)

    @app.get("/api/projects/{p}/jobs")
    def job_list(p: str):
        return {"jobs": jobs.for_project(p)}

    @app.post("/api/jobs/{jid}/cancel")
    def job_cancel(jid: str):
        return jobs.cancel(jid)

    def project_arg(project: str | None):
        return None if not project else root_of(project)

    def settings_view(root: Path | None) -> dict:
        user = config.read_file(config.user_file())
        return {"scope": "project" if root else "user", "file": str(config.target(root)),
                "values": _without_proposers(config.values(root)), "defaults": _without_proposers(config.DEFAULTS),
                "fields": [f for f in config.FIELDS if f["key"] != UNUSED_SETTING],
                "available": {"components": [{"id": i, "label": label, "installed": _installed(i), "note": None if _installed(i)
                                              else "Install the `elastic` extra to use this."} for i, label in config.COMPONENTS]}}

    @app.get("/api/settings")
    def settings_get(project: str | None = None):
        return settings_view(project_arg(project))

    @app.put("/api/settings")
    async def settings_put(request: Request):
        body = await request.json()
        root = project_arg(body.get("project"))
        values = body.get("values")
        if not isinstance(values, dict):
            raise Invalid("Settings come as a table of keys and values.", {"values": "needs a table"})
        if UNUSED_SETTING in values:
            raise Invalid("The order of the ways of finding an alignment is not a setting.", {UNUSED_SETTING: "not taken"})
        config.update(root, values)
        cache.forget(root) if root else None
        return settings_view(root)

    @app.post("/api/settings/reset")
    async def settings_reset(request: Request):
        body = await request.json()
        root = project_arg(body.get("project"))
        config.reset(root, body.get("keys"))
        return settings_view(root)

    @app.post("/api/projects/{p}/export")
    async def export(p: str, request: Request):
        root = root_of(p)
        body = await request.json()
        kind = body.get("kind")
        if kind not in ("transforms", "explorer_csv", "summary"):
            raise Invalid("An export is transforms, explorer_csv or summary.", {"kind": "not an export kind"})
        fmt = body.get("format") or config.values(root)["export.table_format"]
        if fmt not in EXPORT_TYPES:
            raise Invalid("A table is json, csv or tsv.", {"format": "not a table format"})
        items = points_of(body.get("items"))
        wanted = sorted({s for s, _ in items}) or None
        with tempfile.TemporaryDirectory() as tmp:
            try:
                written = export_project(root, kind, Path(tmp), sections=wanted, table_format=fmt, log=lambda m: None,
                                         pairs=items or None)
            except ExportRefused as exc:
                raise Conflict(str(exc)) from None
            except ProjectError as exc:
                raise Invalid(str(exc)) from None
            if len(written) == 1:
                path = written[0]
                data, name = path.read_bytes(), path.name
                media = EXPORT_TYPES[fmt] if kind == "summary" else "application/json" if path.suffix == ".json" else "text/csv"
            else:
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                    for w in written:
                        z.write(w, w.name)
                data, name, media = buf.getvalue(), f"{root.name}_{kind}.zip", "application/zip"
        return Response(data, media_type=media, headers={
            "Content-Disposition": f'attachment; filename="{quote(name)}"', "Cache-Control": "no-store"})

    if static is not None:
        static = Path(static)

        @app.get("/{rest:path}")
        def spa(rest: str):
            if rest.startswith("api/"):
                raise NotFound("There is no such route.")
            target = (static / rest).resolve()
            if rest and target.is_file() and static.resolve() in target.parents:
                return FileResponse(target)
            return FileResponse(static / "index.html")

    return app


def _installed(name: str) -> bool:
    if name == "elastix":
        import importlib.util

        return importlib.util.find_spec("itk") is not None
    if name == "image_features":
        from ..propose import image_features

        return image_features.available()
    return True
