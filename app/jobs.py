"""Job queue: one worker thread runs one task at a time.

Tasks:
- ("transcribe", pid): extract (ffmpeg) -> vad (Silero, GPU) -> asr (GPU) -> lines.
  Each stage writes its result into the project folder, so a job interrupted by a
  restart continues from the last finished stage.
- ("translate", pid, lang): translate lines.json into tr-<lang>.json with a local LLM.
  The translation model stays loaded while the next queued task uses the same model,
  so translating many projects in a row loads it only once.
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import logging
import queue
import shutil
import threading
import time
import traceback

import soundfile as sf

from . import asr, media, mt, projects, vad
from .mt.translate import TranslateOptions, Translator
from .subtitles import Line
from .subtitles import cleanup

log = logging.getLogger("subber.jobs")

STAGES = ["extract", "vad", "asr"]
STAGE_LABEL = {"extract": "Extracting audio", "vad": "Finding speech", "asr": "Transcribing"}


class Events:
    """Fan-out of project updates to WebSocket clients (thread-safe publish)."""

    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.subscribers: set[asyncio.Queue] = set()

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self.subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.subscribers.discard(q)

    def publish(self, message: dict) -> None:
        if not self.loop:
            return
        def deliver():
            for q in list(self.subscribers):
                if q.full():
                    q.get_nowait()
                q.put_nowait(message)
        self.loop.call_soon_threadsafe(deliver)


events = Events()


class Worker:
    def __init__(self) -> None:
        self.q: queue.Queue[tuple] = queue.Queue()
        self.current: tuple | None = None
        self.translator: Translator | None = None
        self.thread = threading.Thread(target=self._run, name="subber-worker", daemon=True)

    def start(self) -> None:
        # Tasks left queued or running by a previous run continue where they stopped.
        # Drafts (uploaded but never started) older than a day are removed.
        cutoff = (_dt.datetime.now().astimezone() - _dt.timedelta(days=1)).isoformat(timespec="seconds")
        pending = []
        for p in projects.all_projects():
            if p.get("state") == "draft" and p.get("created", "") < cutoff:
                projects.delete(p["id"])
                continue
            if p.get("state") in ("queued", "running"):
                projects.update(p["id"], state="queued", status="Waiting in queue")
                pending.append((p.get("queued_at", ""), ("transcribe", p["id"])))
            for lang, t in (p.get("translations") or {}).items():
                if t.get("state") in ("queued", "running"):
                    projects.update_translation(p["id"], lang, state="queued", status="Waiting in queue")
                    pending.append((t.get("queued_at", ""), ("translate", p["id"], lang)))
        for _, task in sorted(pending):
            self.q.put(task)
        self.thread.start()

    def enqueue(self, pid: str) -> None:
        self.q.put(("transcribe", pid))

    def enqueue_translation(self, pid: str, lang: str) -> None:
        self.q.put(("translate", pid, lang))

    def queue_info(self) -> dict:
        return {"running": self.current[1] if self.current else None, "waiting": self.q.qsize()}

    # -------------------------------------------------------------- internals

    def _run(self) -> None:
        while True:
            try:
                task = self.q.get(timeout=3)
            except queue.Empty:
                self._unload_translator()  # nothing more to translate: free the GPU
                continue
            self.current = task
            try:
                if task[0] == "transcribe":
                    self._unload_translator()
                    self._run_transcribe(task[1])
                else:
                    self._run_translate(task[1], task[2])
            finally:
                self.current = None
                vad.unload()

    def shutdown(self) -> None:
        """Called when the server stops: free the translation model (ends llama-server)."""
        self._unload_translator()

    def _unload_translator(self) -> None:
        if self.translator is not None:
            self.translator.unload()
            self.translator = None

    def _run_transcribe(self, pid: str) -> None:
        try:
            p = projects.load(pid)
        except KeyError:
            return  # deleted while waiting
        if p.get("state") != "queued":
            return
        try:
            self._process(pid)
        except Exception as e:  # noqa: BLE001 - report every failure on the project
            log.error("Job %s failed:\n%s", pid, traceback.format_exc())
            self._set(pid, state="error", status=f"Error: {e}", stage=None, progress=None, error=str(e))

    def _run_translate(self, pid: str, lang: str) -> None:
        try:
            p = projects.load(pid)
        except KeyError:
            return
        t = (p.get("translations") or {}).get(lang)
        if not t or t.get("state") != "queued":
            return
        try:
            self._translate(p, lang, t)
        except Exception as e:  # noqa: BLE001
            log.error("Translation %s/%s failed:\n%s", pid, lang, traceback.format_exc())
            self._unload_translator()
            self._set_tr(pid, lang, state="error", status=f"Error: {e}", progress=None, error=str(e))

    def _set_tr(self, pid: str, lang: str, **changes) -> dict:
        p = projects.update_translation(pid, lang, **changes)
        events.publish({"type": "project", "project": projects.summary(p)})
        return p

    def _translate(self, p: dict, lang: str, t: dict) -> None:
        pid = p["id"]
        model = mt.get_model(t["model"])
        lines = [Line(**d) for d in projects.read_json(pid, "lines.json", [])]
        if not lines:
            raise RuntimeError("This project has no subtitle lines to translate.")
        saved = projects.read_json(pid, f"tr-{lang}.json")
        done: list[str | None] = [None] * len(lines)
        if saved and saved.get("model") == model.id and len(saved.get("lines", [])) == len(lines):
            done = saved["lines"]
        self._set_tr(pid, lang, state="running", progress=_frac(done), error=None,
                     status="Loading translation model", started_at=projects.now())
        if self.translator is None or self.translator.model.id != model.id:
            self._unload_translator()
            self.translator = Translator(model)
            self.translator.load()
        o = t.get("options", {})
        opts = TranslateOptions(target=lang, source=p.get("language") or "auto",
                                honorifics=o.get("honorifics", "localize"), profanity=o.get("profanity", "keep"),
                                condense=bool(o.get("condense")), style_note=o.get("style_note", ""))
        t0 = time.monotonic()
        last = [0.0]
        name = mt.language_name(lang)

        def on_batch(cur: list[str | None]) -> None:
            projects.write_json(pid, f"tr-{lang}.json", {"model": model.id, "lines": cur})
            if time.monotonic() - last[0] > 0.5:
                last[0] = time.monotonic()
                f = _frac(cur)
                self._set_tr(pid, lang, progress=round(f, 3), status=f"Translating to {name} · {f:.0%}")

        self._set_tr(pid, lang, status=f"Translating to {name} · {_frac(done):.0%}")
        done = self.translator.translate(lines, opts, done, on_batch)
        projects.write_json(pid, f"tr-{lang}.json", {"model": model.id, "lines": done})
        missing = sum(1 for x in done if not x)
        status = f"{name} · {len(lines)} lines" + (f" · {missing} untranslated" if missing else "")
        self._set_tr(pid, lang, state="done", progress=None, status=status, finished_at=projects.now(),
                     seconds=round(time.monotonic() - t0, 1), untranslated=missing)

    def _set(self, pid: str, **changes) -> dict:
        p = projects.update(pid, **changes)
        events.publish({"type": "project", "project": projects.summary(p)})
        return p

    def _progress(self, pid: str, stage: str, base: str = ""):
        last = [0.0]

        def cb(frac: float) -> None:
            now = time.monotonic()
            if now - last[0] < 0.5 and frac < 1:
                return
            last[0] = now
            self._set(pid, progress=round(frac, 3), status=f"{base or STAGE_LABEL[stage]} · {frac:.0%}")
        return cb

    def _process(self, pid: str) -> None:
        p = self._set(pid, state="running", started_at=projects.now(), error=None)
        opts = p["options"]
        pdir = projects.project_dir(pid)
        audio = pdir / "audio.flac"

        # 1. extract
        if not audio.is_file():
            self._set(pid, stage="extract", progress=None, status=STAGE_LABEL["extract"])
            src = pdir / p["source"]["path"]
            if p["media"].get("ready_audio"):
                shutil.copyfile(src, audio)  # already 16 kHz mono 16-bit (e.g. a SubberConverter file)
            else:
                media.extract(src, audio, track_index=opts["track_index"],
                              channel_mode=opts["channel_mode"], overwrite=True)

        wav, sr = sf.read(audio, dtype="float32")
        if wav.ndim > 1:
            wav = wav.mean(axis=1)
        duration = len(wav) / sr

        # 2. vad
        v = projects.read_json(pid, "vad.json")
        if v is None:
            self._set(pid, stage="vad", progress=0, status=STAGE_LABEL["vad"])
            probs = vad.speech_probs(wav, progress=self._progress(pid, "vad"))
            regions = vad.regions_from_probs(probs, duration)
            chunks = vad.chunk_regions(regions, probs)
            v = {"regions": regions, "chunks": chunks,
                 "speech_seconds": round(sum(e - s for s, e in regions), 1)}
            projects.write_json(pid, "vad.json", v)
            vad.unload()

        # 3. asr
        a = projects.read_json(pid, "asr.json")
        if a is None:
            self._set(pid, stage="asr", progress=0, status="Loading speech model")
            engine = asr.create_engine(opts["asr_model"])
            t0 = time.monotonic()
            engine.load()
            try:
                chunks = [tuple(c) for c in v["chunks"]]
                segs, lang = engine.transcribe(wav, chunks, language=opts["source_language"],
                                               progress=self._progress(pid, "asr"))
            finally:
                engine.unload()
            a = {"model": opts["asr_model"], "language": lang, "segments": segs,
                 "seconds": round(time.monotonic() - t0, 1)}
            projects.write_json(pid, "asr.json", a)

        lines = cleanup(a["segments"], a["language"])
        projects.write_json(pid, "lines.json", [ln.to_dict() for ln in lines])
        lang_name = asr.whisper_languages().get(a["language"], a["language"])
        self._set(pid, state="done", stage=None, progress=None, finished_at=projects.now(),
                  language=a["language"], line_count=len(lines),
                  status=f"Done · {lang_name} · {len(lines)} lines",
                  meta=_meta(duration, a["seconds"]))


def _frac(done: list) -> float:
    return sum(1 for x in done if x is not None) / len(done) if done else 1.0


def _meta(duration: float, asr_seconds: float) -> str:
    h, rem = divmod(int(round(duration)), 3600)
    m, s = divmod(rem, 60)
    length = f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
    speed = f" · ASR {duration / asr_seconds:.0f}× realtime" if asr_seconds > 0 else ""
    return length + speed


worker = Worker()


def probe_upload(pid: str) -> dict:
    """Read the uploaded file and fill in media info + suggested defaults."""
    p = projects.load(pid)
    src = projects.project_dir(pid) / p["source"]["path"]
    info = media.probe(src)
    if not info.tracks:
        raise media.MediaError("This file has no audio track.")
    converter = info.is_converter_file
    ready = media.is_standard_audio(info)
    tracks = [{
        "index": t.index, "language": t.language, "title": t.title, "codec": t.codec,
        "channels": t.channels, "layout": t.layout, "default": t.default, "has_center": t.has_center,
        "commentary": t.is_commentary,
    } for t in info.tracks]
    p["media"] = {
        "duration": info.duration,
        "has_video": info.has_video,
        "tracks": tracks,
        "converter": converter,
        "converter_tags": {k: v for k, v in info.tags.items() if k.startswith("SUBBER_")} if converter else {},
        "ready_audio": ready,
    }
    if converter and info.tags.get("SUBBER_SOURCE_FILENAME"):
        p["name"] = info.tags["SUBBER_SOURCE_FILENAME"]
    projects.save(p)
    return p


def suggested_track(p: dict, language: str) -> int:
    info_tracks = p["media"]["tracks"]
    for t in info_tracks:
        if t["language"].lower() in media.LANGUAGE_TAGS.get(language, {language}) and not t["commentary"]:
            return t["index"]
    for t in info_tracks:
        if t["default"]:
            return t["index"]
    return info_tracks[0]["index"]


