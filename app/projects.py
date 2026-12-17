"""Project storage: one folder per project under data/projects/<id>/ with a project.json."""

from __future__ import annotations

import json
from pathlib import Path

from .config import DATA_DIR

PROJECTS_DIR = DATA_DIR / "projects"


def list_projects() -> list[dict]:
    """Summaries for the sidebar, newest first. Unreadable project files are skipped."""
    if not PROJECTS_DIR.is_dir():
        return []
    items = []
    for f in PROJECTS_DIR.glob("*/project.json"):
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        items.append({
            "id": f.parent.name,
            "name": p.get("name", f.parent.name),
            "status": p.get("status", ""),
            "state": p.get("state", ""),
            "meta": p.get("meta", ""),
            "updated": p.get("updated", ""),
        })
    items.sort(key=lambda p: p["updated"], reverse=True)
    return items
