"""FastAPI application: API under /api, frontend (web/) at /."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import WEB_DIR, ensure_dirs
from .gpu import gpu_status, require_cuda
from .projects import list_projects


def create_app() -> FastAPI:
    require_cuda()
    ensure_dirs()

    app = FastAPI(title="Subber", version=__version__)

    @app.middleware("http")
    async def no_stale_frontend(request: Request, call_next):
        # The frontend has no build step, so make browsers revalidate files on reload.
        response = await call_next(request)
        if not request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True, "version": __version__}

    @app.get("/api/system")
    def system() -> dict:
        return {"version": __version__, "gpu": gpu_status()}

    @app.get("/api/projects")
    def projects() -> list[dict]:
        return list_projects()

    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app
