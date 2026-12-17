"""Paths and settings. Everything lives under the Subber root folder."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(os.environ.get("SUBBER_ROOT", Path(__file__).resolve().parent.parent))
# SUBBER_DATA_DIR lets tests use a temporary folder instead of the user's data/.
DATA_DIR = Path(os.environ.get("SUBBER_DATA_DIR", ROOT / "data"))  # user projects (private)
MODELS_DIR = ROOT / "models"      # ASR and LLM weights
WEB_DIR = ROOT / "web"            # frontend, plain ES modules (no build step)

DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 8190


def ensure_dirs() -> None:
    for d in (DATA_DIR, MODELS_DIR):
        d.mkdir(parents=True, exist_ok=True)
