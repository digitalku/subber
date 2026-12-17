# Subber design decisions

Subber is a local web app that generates subtitles from Japanese audio/video and can translate them (into Indonesian or English). Status: planning, UI mockup done, no app code yet (2026-12-17).

UI mockup (private claude.ai canvas): https://claude.ai/artifact/1NAzbYvSo6ARW7x25tF9WW — editor, New job dialog, Export dialog, password screen.

## Scope
- Single-purpose tool: upload, transcribe, (optionally) translate, edit, download. **No node graph** like ComfyUI.
- **UI language: English only.** All labels, menus and messages are in English.
- **Translation is local/offline only.** No cloud translation API (Claude, Google, ...) for now. The adapter design keeps the door open to add one later.

## v1 scope (decided 2026-12-17)
In v1:
- Input: audio and video (upload or open local file), audio track pick, channel mode, SubberConverter files.
- ASR with selectable model, VAD, line cleanup.
- Translation as a separate step (one or many projects at once), with the style options below.
- Import an existing SRT/VTT/ASS (skip ASR, translate it).
- Editor: table + waveform + player, edit text and timing, split/merge, re-translate a line, glossary.
- Export: SRT, VTT, ASS (Japanese, translation, or bilingual).
- Job queue, presets, simple password.

Later (agreed as good ideas, not in v1):
- Speaker detection (optional), to help pronoun choice in translation.
- Songs/lyrics and sound-effect tags like [music] (optional).
- More target languages, only if the chosen LLM already handles them well with no extra effort. Until then: Indonesian and English.
- Cloud translation API adapter.

## Stack
- Backend: Python 3.12 + FastAPI/uvicorn, same portable layout as `comfylinux/` (`bin/uv`, `python/`, `.venv/`, `env.sh`, `run.sh`, `update.sh`). Separate venv from ComfyUI.
- `./run.sh` checks the GPU first and refuses to start without CUDA (never CPU). Port 8190 (ComfyUI uses 8188).
- Frontend (decided 2026-12-17): **Preact + htm, no build step, no Node.js.** Plain ES modules in `web/`, served as-is by FastAPI; edit and reload. Libraries (Preact, htm, wavesurfer.js) are vendored as ESM files in `web/vendor/` (no CDN at runtime, works offline). The line table uses virtualization (only visible rows rendered). WebSocket for progress. Components can move to a Vite build later if the app ever outgrows this.
- ffmpeg/ffprobe for audio handling (see [audio-format.md](audio-format.md)).
  - Installed from apt on 2026-12-17: version 8.0.1, with NVENC encoders and the `pan`, `adelay`, `aresample`, `silencedetect` filters.
  - Third-party binaries are never committed to git (`bin/` is ignored), which also avoids redistributing GPL ffmpeg builds.

## Layout
```
subber/
  bin/ python/ .venv/   portable tooling (git-ignored)
  app/                  backend
  web/                  frontend (ES modules, served as-is), web/vendor = third-party ESM files
  models/               ASR & LLM models (git-ignored)
  data/                 user projects (uploads, audio, subtitles) - private, git-ignored
  docs/
  env.sh run.sh update.sh
```
`data/` holds the user's content and is treated like ComfyUI's `output/`: do not open it without explicit permission.

## Security (decided 2026-12-17)
- Subber listens on the LAN. A **simple optional password** protects it (goal: keep curious family members out, not real attackers).
- Password set/removed in Settings; stored as a hash; login sets a cookie ("Remember this device for 30 days").
- "Open local file" reads paths on the PC: limit it to configured media folders.

## UI
- Left sidebar: project/job list with status. Main area: video/audio player, waveform with subtitle regions, selected-line panel, line table (start, end, Japanese, translation, reading speed).
- Top bar: queue status, VRAM meter, New job, Settings.
- New job dialog with presets: audio track, channel mode, ASR model, vocal separation, translation on/off, target language, translation model, honorifics, profanity, condense, style note, VRAM warning.
- Job queue, one job at a time, per-stage progress.
- Editor: click a line to seek, inline text edit, drag region edges for timing, split/merge, re-translate a line, glossary, keyboard shortcuts. Lines breaking the rules below get a warning badge.

## Pipeline
```
input → ffmpeg (standard format, or source quality if vocal separation) → [vocal separation]
      → VAD → ASR → line cleanup (split/merge) → [translation] → editor → export
```

## Languages (decided 2026-12-17)
- Subber is not Japanese-only. **The source language follows the ASR model**: a Japanese-only model (kotoba-whisper, anime-whisper) offers Japanese only; a multilingual model (whisper-large-v3) offers every Whisper language plus Auto-detect (majority vote of Whisper's language guess over the longest speech chunks).
- Default source language: **Auto-detect** (decided 2026-12-17). With several audio tracks the dialog warns that Auto-detect uses the picked track (films often default to a dub); a Japanese-only model snaps the source to Japanese.
- **Target languages follow the translation model** in the same way; the source language is never offered as a target.
- Each model declares its languages in its registry entry (`app/asr/__init__.py`, `app/mt/__init__.py`); `/api/options` sends them to the UI.
- The track picker prefers a track in the chosen source language; line-length rules use CJK limits for ja/zh/ko and Latin limits otherwise.
- Subtitle data stores `src` (original text) and `tr` (translation); "No translation" replaces "Japanese only" in the UI.

## Models
- Pluggable: each ASR and translation backend is an adapter, selectable in the UI.
- VRAM: load a model only for its stage, then unload (ASR ~2-6 GB, then translation LLM ~18-20 GB).
- **ASR default: whisper-large-v3** (decided 2026-12-17 after measuring; the user asked whether a better model than kotoba exists). Measured with `tools/asr_eval.py` (VAD + chunking on ~24 min joined clips, Subber's own CER normalization: NFKC, no punctuation/spaces; not comparable to jacer numbers in model cards):

  | Model | FLEURS ja (read, 100 clips) | JVNV (emotional acted, 150 clips) | Speed (3090) | Timestamps |
  |---|---|---|---|---|
  | whisper-large-v3 | **5.2 %** | **2.0 %** | ~100× realtime | yes, adds 、!? |
  | kotoba-whisper v2.0 | 7.9 % | 3.1 % | ~200× | yes, little punctuation |
  | anime-whisper | 9.3 % | 3.1 % | ~190× | no (one segment per VAD chunk, lines split by length) |

  Clean audio only so far; film audio with music/noise still to test (whisper-large-v3 is known to hallucinate on music; VAD limits that). Size on disk says little: kotoba is large-v3's encoder with a 2-layer decoder.
- Other ASR candidates, not yet tested (need extra runtimes): Haas-ja-v1.0 (NeMo, Japanese, model card claims the best open-model CER), Kanaria v1.0 (ONNX RNN-T, Japanese), Qwen3-ASR-1.7B + Qwen3-ForcedAligner-0.6B (30 languages incl. Indonesian, claims robustness to music), Qwen3-ASR-1.7B + Qwen3-ForcedAligner-0.6B (precise timestamps), Haas-ja-v1.0 (new, to test), anime-whisper (anime/game). Prefer the transformers + torch cu130 path; faster-whisper (CTranslate2, CUDA 12) only after checking compatibility.
- Translation candidates (local, GGUF via llama.cpp or transformers): Gemma 4 31B IT QAT (**default**, picked in the blind comparison), Hy-MT3 30B-A3B, Hy-MT3 7B (see Translation models below).
- Translate with an LLM in batches with surrounding context and a glossary, keeping line numbers so timing is preserved.

## Translation options (decided 2026-12-17)
- Target languages follow the translation model (see Languages below). Default target: Indonesian.
- **Honorifics**: default **Localize** (田中さん → "Pak Tanaka", or just the name where that fits better); option **Keep** for fansub style ("Tanaka-san").
- **Profanity**: default **Keep** (faithful register), option Soften. See below.
- **Condense long lines**: optional, off by default. When on, the LLM shortens only lines that break the reading-speed limit.
- Free-text style note per job (e.g. "casual Jakarta slang, gue/lo between friends").

### Natural register, profanity kept
- Rude/vulgar speech stays rude in the translation. Japanese roughness lives mostly in register (てめえ, くそ, ふざけんな, verb forms); map it to natural Indonesian slang/profanity (gue/lo, bangsat, anjing, brengsek), never softened or censored by default.
- The system prompt frames the task as film subtitle translation of fiction and asks to keep tone and profanity.
- Detect refusals and sanitizing: line count mismatch, refusal phrases, or empty lines → retry the batch, then fall back to another model. Decensored (abliterated/"heretic") variants are **optional only**: added as an extra adapter only if testing shows the normal models keep softening.

## Translation workflow (decided 2026-12-17)
- **Transcription and translation are separate steps.** A New job only transcribes (or imports a subtitle file). Translation runs from **Translate…**, for one or many finished projects at once; the queue keeps the translation model loaded while consecutive tasks use the same model, so a batch of films loads the ~18 GB model once. Reasons: the transcript can be corrected first, and a project can be translated again (another language or model) without transcribing again.
- A project can hold several translations: `tr-<lang>.json` next to `lines.json`; export picks original, one translation, or bilingual.
- **Subtitle import** (SRT, WebVTT, ASS/SSA) is in v1 now (the user asked for it): timing kept as is, encoding detected (UTF-8/16, Shift-JIS, GB18030, cp1252), whole-line italics and top position kept and re-applied to the translation, language guessed from the text and confirmed in the dialog. Imported subtitles cannot be transcribed (no audio).
- **Runtime: llama.cpp** (`llama-server`, prebuilt Ubuntu CUDA build in `bin/llama/`, started as a child process only while translating, every layer on the GPU; the start fails if the log shows no CUDA offload). All candidates ship official GGUF files.
- **Candidates** (Q4, ~5–20 GB): Gemma 4 31B IT QAT (Google's official 4-bit QAT GGUF), Hy-MT3 30B-A3B (Tencent, dedicated translation model, Nov 2026, replaces Hy-MT2), Hy-MT3 7B (small). Default after the blind JA→ID comparison on `tests/fixtures/dialogue-ja.srt` (original dialogue written for Subber: casual, polite, honorifics, rough/profane, split sentences, two-speaker line).
- **How a file is translated**: batches of 24 lines with the previous 8 lines (source + translation) and the next 4 as context; output constrained by a JSON schema with exactly one key per line (lines can't be merged, dropped or split); refusals, empty or untranslated lines → retry with higher temperature, then split the batch; the file is cut into 4 contiguous parts translated in parallel (llama-server slots); progress saved after every batch, so a restart resumes.
- First runs on `tests/fixtures/dialogue-ja.srt` (40 lines, JA→ID, RTX 3090): Hy-MT3 7B 5.2 s, Gemma 4 31B QAT 12.7 s (load 2 s; largest request 1,280 tokens). Gemma 31B needs `ctx_per_slot` 4096 (17.6 GB weights + KV cache; 4×8192 ran out of VRAM). Gemma kept register per speaker (boss "saya/kamu", polite victim "saya", thugs "gue/lo"), localized honorifics and names correctly; the 7B mixed up register (boss using "gue/lo"), misread ゆきちゃん as "Yukichi" and kept "-kun". Hy-MT3 30B-A3B: 5.0 s (largest request 1,518 tokens; fits with 4×8192 context). Blind comparison page for the user: `testdata/mt-compare/compare.html` (built by `tools/mt_compare.py`; answer key next to it). **Result (2026-12-18): the user picked column B = Gemma 4 31B QAT, so it stays the default** (A = Hy-MT3 7B, C = Hy-MT3 30B-A3B). Slower (~2.5×) but the best register and naturalness; the Hy-MT3 models stay selectable for speed.
- Prompt style per model: Gemma gets a system prompt with rules; Hy-MT models (no system prompt) get their own "background + translation tasks + source text" format.

## Subtitle line rules (proposed defaults, editable in Settings)
Based on common professional practice (e.g. Netflix timed-text style guides):

| Rule | Indonesian / English | Japanese |
|---|---|---|
| Max characters per line | 42 | 16 (Netflix uses 13) |
| Max lines per subtitle | 2 | 2 |
| Reading speed | ≤ 17 cps Indonesian, ≤ 20 cps English | not enforced (transcript of real speech) |
| Duration | 0.83 s (5/6 s) – 7 s | same |
| Gap between subtitles | ≥ 83 ms (2 frames at 24 fps) | same |

Rules produce warnings in the editor and drive line breaking at export; they never silently drop text.

## Subtitle display (ASS export; SRT/VTT use the player's style)
Proposed default style, at PlayRes 1920×1080:
- Translation (bottom line): Noto Sans SemiBold, size 64, white `#FFFFFF`, black outline 3.5, shadow 1.5, bottom margin 60.
- Japanese (bilingual only): Noto Sans JP Medium, size 46, pale yellow `#FFE9A8`, same outline, placed **directly above** the translation; option to put it at the **top of the screen** instead.
- Fonts are free (SIL OFL). The player needs them installed, otherwise it falls back to another font.
- Bilingual SRT/VTT: Japanese line first, translation below, in the same cue.

## Translation is optional
- New job dialog: "Japanese only" or "Translate". Without translation the LLM is never loaded.
- The editor has a Translate button, so a Japanese-only job can be corrected first and translated later.
- Export anytime: Japanese only (`name.ja.srt`), translation only (`name.id.srt` / `name.en.srt`), or bilingual (`name.ja-id.ass`); formats SRT, VTT, ASS.

## Main use case: films (decided 2026-12-17)
- Long input (~1.5-3 h), natural speech, background music and effects, often 5.1 audio and several audio tracks.
- Audio: pick the Japanese track; for 5.1/7.1 extract the center channel (FC) by default (see audio-format.md). Vocal separation is a useful option for music-heavy scenes.
- Default ASR: general-purpose models; anime-whisper stays available but is not the default (trained on game dialogue).
- Long files: VAD-based chunking, resumable stages, progress with ETA.
- Translation needs wide context and a glossary for character names and terms kept consistent across the whole film.

## Input: audio and video (decided 2026-12-17)
- Accept both. Video is never re-encoded for ASR: Subber only extracts the chosen audio track with ffmpeg (seconds to ~1 min for a full film).
- Two ways in: browser upload (needed from other LAN devices), and "open local file" by server-side path, which avoids copying multi-GB films. Uploaded videos can be deleted after extraction; the extracted audio is kept.
- Browser playback: MP4/H.264/AAC plays natively; MKV, HEVC, AC3/DTS/TrueHD often don't. For those, offer audio-only editing (waveform) by default and an optional low-res preview proxy (H.264 + AAC) generated on the GPU (NVENC).

## SubberConverter (separate app, built in another session)
- Optional local tool that extracts the audio from a video so only a small file is uploaded to Subber. Spec: [subberconverter-spec.md](subberconverter-spec.md).
- Output: `<video basename>.subber.flac` (FLAC 16-bit 16 kHz mono, with `SUBBER_*` metadata tags). Subber must read these tags (source file name for subtitle naming, track info) and skip extraction for such files.
- Subber's own video extraction uses the same rules (track pick, channel mode, timeline offset).
- Order: build SubberConverter only after Subber v1 runs. Subber's extraction code runs the spec's acceptance tests first, so the spec is already verified when the converter is built.

## Development
- Git repo in `subber/`, remote `origin` = git@github.com:digitalku/subber.git (since 2026-12-18). Push only when the user asks.
- Testing never uses the user's own media. Test material: public Japanese speech datasets with permissive licenses, plus synthetic test files made with ffmpeg (5.1 mixes, audio delay, music under speech). See [test-material.md](test-material.md).

## Progress / next steps
Done (2026-12-17): design notes, UI mockup, scaffold (`env.sh`, `run.sh`, `update.sh`), venv with torch 2.14.1+cu130, FastAPI skeleton, first git commit.

Next:
1. ~~Startup test after the reboot~~ — passed 2026-12-17: `/api/system` shows the RTX 3090 (driver 595.112, torch 2.14.1+cu130, CUDA 13.0).
2. ~~Media module~~ — done 2026-12-17: `app/media.py` (probe, track pick, channel mode, timeline offset, FLAC extraction with `SUBBER_*` tags, validation, standard-format check). `tests/test_media.py`: 13 tests incl. all spec acceptance tests, pass with ffmpeg 8.0.1. Run: `source env.sh && python -m pytest -q`.
3. ~~Frontend shell~~ — done 2026-12-17: `web/` (Preact 11.3 + htm 3.1, vendored by `tools/vendor.sh`): top bar with live GPU/VRAM, project sidebar (`/api/projects`), drop zone, New job dialog (options only; "Add to queue" disabled until step 4). Checked in headless Chromium with `tools/ui_check.py` (no console errors, dialog behaviour, phone width).
4. ~~Job queue + ASR + VAD~~ — done 2026-12-17: upload (raw body, streamed) → draft project with track list → options → queue (one worker thread, resumable stages extract/vad/asr) → lines → SRT/VTT download; live updates over WebSocket. Silero VAD batched on the GPU (~1600× realtime); kotoba-whisper v2.0: CER 7.9 % on 100 FLEURS clips joined into 24 min, all 216 lines timed inside their clip, 252× realtime. `tools/asr_eval.py`, `tools/make_samples.py` (synthetic 5.1 film), `tools/ui_check.py --sample` (end-to-end in the browser).
4b. ~~ASR comparison~~ — done for the Whisper family (see Models); whisper-large-v3 is now the default. Next candidates: Haas-ja, Qwen3-ASR, tested in a separate venv first so NeMo/vLLM pins can't break the main one.
5. ~~Subtitle import, separate translation step, translation (llama.cpp), blind JA→ID comparison~~ — done 2026-12-18; Gemma 4 31B QAT is the default.

**v1 released 2026-12-18** (tag `v1.0`): upload or import → transcribe → translate (one or many projects) → download SRT/VTT (source, translation, bilingual). The user treats everything below as optional add-ons, built whenever wanted.

## TODO (add-ons, no fixed order)
- [ ] Editor: waveform (wavesurfer), edit text and timing per line, split/merge lines.
- [ ] Re-translate one line or a selection.
- [ ] Name glossary (per project or shared per series, suggested names from frequent terms; changed entry → re-translate only the lines that use it).
- [ ] ASS export with the default style (see Subtitle style).
- [ ] Vocal separation for music/SFX-heavy scenes (option exists in the dialog, not implemented).
- [ ] Password for LAN access.
- [ ] Test on film audio with music and noise; tune VAD/line rules from real results.
- [ ] Per-sentence language detection for mixed-language films.
- [ ] More ASR candidates: Haas-ja, Qwen3-ASR (separate venv first).
- [ ] Prompt tuning: keep one speaker's register consistent (gue vs aku switches); 部長 rendered as "Manajer".
- [ ] Warn or queue-block when ComfyUI holds the GPU (Gemma needs ~22 GB VRAM).
- [ ] SubberConverter (separate app, built in another session on another device; spec: [subberconverter-spec.md](subberconverter-spec.md)).

## Open questions
- None right now.
