"""FastAPI application: API under /api, frontend (web/) at /."""

from __future__ import annotations

import asyncio
import re
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, asr, jobs, media, mt, projects, subformats
from .config import WEB_DIR, ensure_dirs
from .gpu import gpu_status, require_cuda
from .subtitles import Line, to_srt, to_vtt

_BAD_NAME = re.compile(r"[\x00-\x1f/\\]")


class JobOptions(BaseModel):
    track_index: int
    channel_mode: Literal["center", "downmix", "left", "right"]
    asr_model: str = "whisper-large-v3"
    source_language: str = "auto"
    vocal_separation: bool = False


class ImportOptions(BaseModel):
    language: str = Field(..., min_length=2, max_length=8)


class TranslateRequest(BaseModel):
    projects: list[str] = Field(..., min_length=1, max_length=500)
    target_language: str
    mt_model: str
    honorifics: Literal["localize", "keep"] = "localize"
    profanity: Literal["keep", "soften"] = "keep"
    condense: bool = False
    style_note: str = Field("", max_length=500)
    replace: bool = False  # translate again even if a translation into this language exists


def create_app(start_worker: bool = True) -> FastAPI:
    require_cuda()
    ensure_dirs()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        jobs.events.bind(asyncio.get_running_loop())
        if start_worker and not jobs.worker.thread.is_alive():
            jobs.worker.start()
        yield
        jobs.worker.shutdown()

    app = FastAPI(title="Subber", version=__version__, lifespan=lifespan)

    @app.middleware("http")
    async def no_stale_frontend(request: Request, call_next):
        # The frontend has no build step, so make browsers revalidate files on reload.
        response = await call_next(request)
        if not request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    # ------------------------------------------------------------ system

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True, "version": __version__}

    @app.get("/api/system")
    def system() -> dict:
        return {"version": __version__, "gpu": gpu_status(), "queue": jobs.worker.queue_info()}

    @app.get("/api/options")
    def options() -> dict:
        return {
            "asr_models": [m.to_dict() for m in asr.MODELS],
            "mt_models": [m.to_dict() for m in mt.MODELS],
            "vocal_separation": False,  # not built yet
        }

    # ------------------------------------------------------------ projects

    @app.get("/api/projects")
    def list_projects() -> list[dict]:
        return projects.list_projects()

    @app.post("/api/projects")
    async def upload(request: Request, filename: str = Query(..., min_length=1, max_length=255)) -> dict:
        """Create a project from a raw file upload (request body = file bytes)."""
        name = _BAD_NAME.sub("_", filename).strip(" .") or "upload"
        pid = projects.new_id()
        pdir = projects.project_dir(pid)
        (pdir / "source").mkdir(parents=True)
        dest = pdir / "source" / name
        size = 0
        try:
            with open(dest, "wb") as f:
                async for chunk in request.stream():
                    f.write(chunk)
                    size += len(chunk)
        except Exception:
            projects.delete(pid)
            raise
        if size == 0:
            projects.delete(pid)
            raise HTTPException(400, "The upload was empty.")
        projects.save({
            "id": pid, "name": name, "created": projects.now(), "state": "draft",
            "status": "Not started", "source": {"filename": name, "path": f"source/{name}", "size": size},
        })
        if subformats.is_subtitle_file(name):
            try:
                lines, enc = subformats.parse(dest.read_bytes(), name)
            except subformats.SubtitleError as e:
                projects.delete(pid)
                raise HTTPException(400, str(e)) from e
            projects.write_json(pid, "lines.json", [ln.to_dict() for ln in lines])
            return projects.update(pid, kind="subtitle", encoding=enc, line_count=len(lines),
                                   guessed_language=subformats.guess_language(lines),
                                   media={"duration": lines[-1].end})
        try:
            p = await asyncio.to_thread(jobs.probe_upload, pid)
        except media.MediaError as e:
            projects.delete(pid)
            raise HTTPException(400, str(e)) from e
        p["suggested"] = {lang: jobs.suggested_track(p, lang) for lang in ("ja", "en")}
        return p

    @app.get("/api/projects/{pid}")
    def get_project(pid: str) -> dict:
        p = _load(pid)
        p["lines"] = projects.read_json(pid, "lines.json", [])
        p["tr"] = {lang: (projects.read_json(pid, f"tr-{lang}.json") or {}).get("lines", [])
                   for lang in (p.get("translations") or {})}
        return p

    @app.post("/api/projects/{pid}/import")
    def finish_import(pid: str, opts: ImportOptions) -> dict:
        p = _load(pid)
        if p.get("kind") != "subtitle" or p["state"] != "draft":
            raise HTTPException(409, "This project is not a subtitle import waiting to be confirmed.")
        n = p.get("line_count", 0)
        name = asr.whisper_languages().get(opts.language, opts.language)
        p = projects.update(pid, state="done", language=opts.language, finished_at=projects.now(),
                            status=f"Imported · {name} · {n} lines",
                            meta=f"{p.get('source', {}).get('filename', '').rsplit('.', 1)[-1].upper()} · {p.get('encoding')}")
        jobs.events.publish({"type": "project", "project": projects.summary(p)})
        return p

    @app.post("/api/translate")
    def translate(req: TranslateRequest) -> dict:
        try:
            model = mt.get_model(req.mt_model)
        except KeyError as e:
            raise HTTPException(400, str(e)) from e
        if not model.installed:
            raise HTTPException(400, f"{model.label} is not installed.")
        if req.target_language not in {l["id"] for l in model.target_options()}:
            raise HTTPException(400, f"{model.label} does not translate into '{req.target_language}'.")
        queued, skipped = [], []
        for pid in dict.fromkeys(req.projects):
            p = _load(pid)
            existing = (p.get("translations") or {}).get(req.target_language, {})
            if p["state"] != "done" or p.get("language") == req.target_language \
                    or existing.get("state") in ("queued", "running") \
                    or (existing.get("state") == "done" and not req.replace):
                skipped.append(pid)
                continue
            if req.replace or existing.get("model") != model.id:
                (projects.project_dir(pid) / f"tr-{req.target_language}.json").unlink(missing_ok=True)
            p = projects.update_translation(
                pid, req.target_language, state="queued", status="Waiting in queue", progress=0,
                model=model.id, queued_at=projects.now(), error=None,
                options=req.model_dump(include={"honorifics", "profanity", "condense", "style_note"}))
            jobs.worker.enqueue_translation(pid, req.target_language)
            jobs.events.publish({"type": "project", "project": projects.summary(p)})
            queued.append(pid)
        return {"queued": queued, "skipped": skipped}

    @app.post("/api/projects/{pid}/start")
    def start(pid: str, opts: JobOptions) -> dict:
        p = _load(pid)
        if p["state"] not in ("draft", "error"):
            raise HTTPException(409, f"Project is {p['state']}.")
        if opts.track_index not in {t["index"] for t in p["media"]["tracks"]}:
            raise HTTPException(400, "Unknown audio track.")
        try:
            model = asr.get_model(opts.asr_model)
        except KeyError as e:
            raise HTTPException(400, str(e)) from e
        if not model.installed:
            raise HTTPException(400, f"{model.label} is not installed.")
        if not model.supports(opts.source_language):
            raise HTTPException(400, f"{model.label} does not support '{opts.source_language}'.")
        if p.get("kind") == "subtitle":
            raise HTTPException(409, "Subtitle imports have no audio to transcribe.")
        if opts.vocal_separation:
            raise HTTPException(400, "Vocal separation is not available yet.")
        track = next(t for t in p["media"]["tracks"] if t["index"] == opts.track_index)
        if opts.channel_mode == "center" and not track["has_center"]:
            raise HTTPException(400, "This track has no center channel.")
        p = projects.update(pid, options=opts.model_dump(), state="queued", status="Waiting in queue",
                            queued_at=projects.now(), error=None)
        jobs.worker.enqueue(pid)
        jobs.events.publish({"type": "project", "project": projects.summary(p)})
        return p

    @app.delete("/api/projects/{pid}")
    def delete_project(pid: str) -> dict:
        p = _load(pid)
        busy = p["state"] == "running" or any(
            t.get("state") == "running" for t in (p.get("translations") or {}).values())
        if busy:
            raise HTTPException(409, "A job for this project is running; wait until it finishes.")
        projects.delete(pid)
        jobs.events.publish({"type": "deleted", "id": pid})
        return {"ok": True}

    @app.get("/api/projects/{pid}/export")
    def export(pid: str, format: Literal["srt", "vtt"] = "srt",
               content: Literal["src", "tr", "both"] = "src", lang: str = "") -> Response:
        p = _load(pid)
        lines = [Line(**d) for d in projects.read_json(pid, "lines.json", [])]
        if not lines:
            raise HTTPException(404, "No subtitles yet.")
        src = p.get("language") or "und"
        if content != "src":
            tr = (projects.read_json(pid, f"tr-{lang}.json") or {}).get("lines") if lang else None
            if not tr or len(tr) != len(lines):
                raise HTTPException(404, "No translation into this language.")
            for ln, t in zip(lines, tr):
                ln.tr = t or ""
        text = to_srt(lines, content, src, lang) if format == "srt" else to_vtt(lines, content, src, lang)
        tag = {"src": src, "tr": lang, "both": f"{src}-{lang}"}[content]
        stem = p["name"].rsplit(".", 1)[0] if "." in p["name"] else p["name"]
        filename = f"{stem}.{tag}.{format}"
        return Response(text, media_type="text/plain; charset=utf-8", headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{_quote(filename)}"})

    # ------------------------------------------------------------ live updates

    @app.websocket("/api/events")
    async def ws_events(ws: WebSocket):
        await ws.accept()
        q = jobs.events.subscribe()

        async def forward():
            while True:
                await ws.send_json(await q.get())

        async def watch_disconnect():
            # The client never sends; receive() returns when it disconnects or the server stops.
            while (await ws.receive())["type"] != "websocket.disconnect":
                pass

        tasks = [asyncio.create_task(forward()), asyncio.create_task(watch_disconnect())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            jobs.events.unsubscribe(q)

    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


def _load(pid: str) -> dict:
    try:
        return projects.load(pid)
    except KeyError as e:
        raise HTTPException(404, "Project not found.") from e


def _quote(s: str) -> str:
    from urllib.parse import quote
    return quote(s, safe="")
