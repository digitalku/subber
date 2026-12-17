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

from . import __version__, asr, jobs, media, mt, projects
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
    translate: bool = False
    target_language: str = "id"
    mt_model: str = "gemma-4-31b"
    honorifics: Literal["localize", "keep"] = "localize"
    profanity: Literal["keep", "soften"] = "keep"
    condense: bool = False
    style_note: str = Field("", max_length=500)


def create_app(start_worker: bool = True) -> FastAPI:
    require_cuda()
    ensure_dirs()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        jobs.events.bind(asyncio.get_running_loop())
        if start_worker and not jobs.worker.thread.is_alive():
            jobs.worker.start()
        yield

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
        return p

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
        if opts.translate or opts.vocal_separation:
            raise HTTPException(400, "Translation and vocal separation are not available yet.")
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
        if p["state"] == "running":
            raise HTTPException(409, "The job is running; wait until it finishes.")
        projects.delete(pid)
        jobs.events.publish({"type": "deleted", "id": pid})
        return {"ok": True}

    @app.get("/api/projects/{pid}/export")
    def export(pid: str, format: Literal["srt", "vtt"] = "srt",
               content: Literal["src", "tr", "both"] = "src") -> Response:
        p = _load(pid)
        lines = [Line(**d) for d in projects.read_json(pid, "lines.json", [])]
        if not lines:
            raise HTTPException(404, "No subtitles yet.")
        text = to_srt(lines, content) if format == "srt" else to_vtt(lines, content)
        src = p.get("language", "und")
        tag = {"src": src, "tr": p.get("options", {}).get("target_language", "tr"),
               "both": f"{src}-{p.get('options', {}).get('target_language', 'tr')}"}[content]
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
