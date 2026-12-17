"""FastAPI application: API under /api, frontend (web/) at /."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import WEB_DIR, ensure_dirs
from .gpu import gpu_status, require_cuda


def create_app() -> FastAPI:
    require_cuda()
    ensure_dirs()

    app = FastAPI(title="Subber", version=__version__)

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True, "version": __version__}

    @app.get("/api/system")
    def system() -> dict:
        return {"version": __version__, "gpu": gpu_status()}

    if (WEB_DIR / "index.html").is_file():
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    else:
        @app.get("/", response_class=HTMLResponse)
        def placeholder() -> str:
            return (
                "<!doctype html><meta charset='utf-8'><title>Subber</title>"
                "<body style='font-family:sans-serif;background:#0F1114;color:#E7EAEE;padding:40px'>"
                "<h1>Subber</h1><p>The backend is running. The web UI is not there yet "
                "(<code>web/index.html</code> is missing).</p>"
                "<p><a style='color:#F0A23B' href='/api/system'>/api/system</a></p></body>"
            )

    return app
