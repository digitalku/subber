# CLAUDE.md — Subber

Subber is a local web app (FastAPI + browser UI) that turns Japanese audio/video (mainly films) into subtitles and can translate them into Indonesian or English with local models. Decisions live in `docs/design.md`; read it before working here. Audio rules: `docs/audio-format.md`. SubberConverter contract: `docs/subberconverter-spec.md`.

- Reply to the user in the language they write in (usually Indonesian). Write code, UI text, and project notes in **English only**.
- **GPU only** for all AI work (ASR, translation, vocal separation), tests included. `run.sh` must refuse to start without CUDA. ffmpeg decoding on the CPU is fine.
- **Privacy:** never open, list, or describe files in `data/` (the user's media, transcripts, subtitles) without explicit permission for that session. Test only with public or synthetic test material.
- Use the portable `bin/uv` with `.venv/` (Python 3.12). Never the system Python or pip.
- Translation is local/offline only for now (no cloud API).
- Keep `docs/design.md` up to date when a decision changes. `docs/subberconverter-spec.md` is the single source of truth for the converter contract; bump `SUBBER_FORMAT` on contract changes.
- Git remote: `origin` = git@github.com:digitalku/subber.git (added 2026-12-18 at the user's request). Push only when the user asks.

## Testing
- `source env.sh && python -m pytest -q`: media acceptance tests (synthetic files, ffmpeg) + API tests (need the GPU).
- UI: start `./run.sh --port 8199` in the background, then `python tools/ui_check.py --shots <scratchpad dir>` (headless Chromium from `.playwright/`, git-ignored). Look at the screenshots after UI changes, then stop the server.
- Frontend libraries are vendored in `web/vendor/`; update them with `tools/vendor.sh` (no Node.js).
