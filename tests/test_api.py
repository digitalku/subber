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


FIXTURE = __import__("pathlib").Path(__file__).parent / "fixtures" / "dialogue-ja.srt"


def test_subtitle_import_and_export():
    c = client()
    r = c.post("/api/projects?filename=dialogue-ja.srt", content=FIXTURE.read_bytes())
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["kind"] == "subtitle" and p["state"] == "draft"
    assert p["line_count"] == 40 and p["encoding"] == "cp932" and p["guessed_language"] == "ja"
    # drafts are hidden until confirmed; confirm the import
    r = c.post(f"/api/projects/{p['id']}/import", json={"language": "ja"})
    assert r.status_code == 200 and r.json()["state"] == "done"
    # transcription makes no sense for a subtitle import
    r = c.post(f"/api/projects/{p['id']}/start", json={"track_index": 0, "channel_mode": "downmix"})
    assert r.status_code in (400, 409)
    srt = c.get(f"/api/projects/{p['id']}/export?format=srt").text
    assert srt.count("-->") == 40 and "<i>（電話）もしもし" in srt
    assert c.get(f"/api/projects/{p['id']}/export?format=srt&content=tr&lang=id").status_code == 404
    c.delete(f"/api/projects/{p['id']}")


def test_translate_validates_model_and_language():
    c = client()
    r = c.post("/api/translate", json={"projects": ["20260101-000000-abcd"], "target_language": "id",
                                       "mt_model": "no-such-model"})
    assert r.status_code == 400
    from app import mt
    missing = next((m for m in mt.MODELS if not m.installed), None)
    if missing:
        r = c.post("/api/translate", json={"projects": ["20260101-000000-abcd"], "target_language": "id",
                                           "mt_model": missing.id})
        assert r.status_code == 400 and "not installed" in r.json()["detail"]
