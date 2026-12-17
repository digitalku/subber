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


def test_tests_use_temporary_data_dir():
    from app import config
    assert config.DATA_DIR != config.ROOT / "data"
    assert "subber-test-data-" in str(config.DATA_DIR)


def test_projects_is_a_list():
    r = client().get("/api/projects")
    assert r.status_code == 200 and r.json() == []


def test_options_follow_models():
    o = client().get("/api/options").json()
    kotoba = next(m for m in o["asr_models"] if m["id"] == "kotoba-whisper-v2")
    assert [l["id"] for l in kotoba["languages"]] == ["ja"]
    large = next(m for m in o["asr_models"] if m["id"] == "whisper-large-v3")
    ids = [l["id"] for l in large["languages"]]
    assert ids[0] == "auto" and "en" in ids and "ja" in ids


def test_upload_rejects_file_without_audio(tmp_path):
    import subprocess
    f = tmp_path / "silent.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc=duration=1:rate=10:size=64x64", "-c:v", "libx264", str(f)], check=True)
    r = client().post("/api/projects?filename=silent.mp4", content=f.read_bytes())
    assert r.status_code == 400 and "no audio" in r.json()["detail"]
    assert client().get("/api/projects").json() == []


def test_frontend_served_without_build():
    c = client()
    index = c.get("/")
    assert index.status_code == 200 and 'type="importmap"' in index.text
    assert index.headers["cache-control"] == "no-cache"
    for path in ("/js/main.js", "/vendor/preact.mjs", "/vendor/preact-hooks.mjs", "/vendor/htm.mjs", "/css/app.css"):
        r = c.get(path)
        assert r.status_code == 200, path
    assert "javascript" in c.get("/vendor/preact.mjs").headers["content-type"]
