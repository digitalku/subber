"""Project storage: one folder per project under data/projects/<id>/.

project.json   state, options, media info, progress
source/<file>  the uploaded file
audio.flac     extracted audio (16 kHz mono), unless the upload already was one
vad.json       speech regions and ASR chunks
asr.json       raw ASR segments
lines.json     subtitle lines (what the editor shows and export writes)
tr-<lang>.json translation into <lang>: {"model", "lines": [text or null, ...]} aligned to lines.json
"""

from __future__ import annotations

import datetime as _dt
import json
import re
import secrets
import shutil
import threading
from pathlib import Path

from . import config

_lock = threading.RLock()
_ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{4}$")


def projects_dir() -> Path:
    return config.DATA_DIR / "projects"


def now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def new_id() -> str:
    return _dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)


def project_dir(pid: str) -> Path:
    if not _ID.match(pid):
        raise KeyError(pid)
    return projects_dir() / pid


def load(pid: str) -> dict:
    f = project_dir(pid) / "project.json"
    if not f.is_file():
        raise KeyError(pid)
    with _lock:
        return json.loads(f.read_text(encoding="utf-8"))


def save(p: dict) -> dict:
    p["updated"] = now()
    d = project_dir(p["id"])
    d.mkdir(parents=True, exist_ok=True)
    with _lock:
        tmp = d / "project.json.tmp"
        tmp.write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(d / "project.json")
    return p


def update(pid: str, **changes) -> dict:
    with _lock:
        p = load(pid)
        p.update(changes)
        return save(p)


def update_translation(pid: str, lang: str, **changes) -> dict:
    """Change one entry of p["translations"][lang] (state, progress, status, ...)."""
    with _lock:
        p = load(pid)
        entry = p.setdefault("translations", {}).setdefault(lang, {})
        entry.update(changes)
        return save(p)


def delete(pid: str) -> None:
    shutil.rmtree(project_dir(pid), ignore_errors=True)


def read_json(pid: str, name: str, default=None):
    f = project_dir(pid) / name
    if not f.is_file():
        return default
    return json.loads(f.read_text(encoding="utf-8"))


def write_json(pid: str, name: str, data) -> None:
    d = project_dir(pid)
    tmp = d / (name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(d / name)


def all_projects() -> list[dict]:
    root = projects_dir()
    if not root.is_dir():
        return []
    items = []
    for f in root.glob("*/project.json"):
        try:
            items.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    items.sort(key=lambda p: p.get("created", ""), reverse=True)
    return items


def summary(p: dict) -> dict:
    """What the sidebar needs."""
    return {
        "id": p["id"],
        "name": p.get("name", p["id"]),
        "state": p.get("state", ""),
        "status": p.get("status", ""),
        "stage": p.get("stage"),
        "progress": p.get("progress"),
        "meta": p.get("meta", ""),
        "kind": p.get("kind", "media"),
        "language": p.get("language"),
        "line_count": p.get("line_count"),
        "translations": {k: {f: v.get(f) for f in ("state", "status", "progress", "model")}
                         for k, v in (p.get("translations") or {}).items()},
        "created": p.get("created", ""),
        "updated": p.get("updated", ""),
    }


def list_projects() -> list[dict]:
    return [summary(p) for p in all_projects()]
