"""API and static-file smoke tests. Needs the GPU (the app refuses to start without CUDA)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app


def client() -> TestClient:
    return TestClient(create_app())


def test_system_reports_gpu():
    gpu = client().get("/api/system").json()["gpu"]
    assert gpu["available"] is True
    assert gpu["vram_total_gb"] > 0


def test_projects_is_a_list():
    r = client().get("/api/projects")
    assert r.status_code == 200 and isinstance(r.json(), list)


def test_frontend_served_without_build():
    c = client()
    index = c.get("/")
    assert index.status_code == 200 and 'type="importmap"' in index.text
    assert index.headers["cache-control"] == "no-cache"
    for path in ("/js/main.js", "/vendor/preact.mjs", "/vendor/preact-hooks.mjs", "/vendor/htm.mjs", "/css/app.css"):
        r = c.get(path)
        assert r.status_code == 200, path
    assert "javascript" in c.get("/vendor/preact.mjs").headers["content-type"]
