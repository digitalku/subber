"""Evaluate VAD + ASR on FLEURS clips joined into one long recording.

Joining clips with pauses simulates long-form audio (like a film), so this checks VAD,
chunking and timestamps, not just per-clip accuracy.

Usage: python tools/asr_eval.py [--model kotoba-whisper-v2] [--dataset fleurs|jvnv] [--n 100] [--gap 1.5] [--language ja]
Test data: testdata/fleurs-ja/, testdata/jvnv/ (see docs/test-material.md).
"""

from __future__ import annotations

import argparse
import csv
import random
import re
import sys
import time
import unicodedata
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import asr, vad  # noqa: E402
from app.subtitles import cleanup  # noqa: E402

SR = 16000
ROOT = Path(__file__).resolve().parent.parent
FLEURS = ROOT / "testdata" / "fleurs-ja"
JVNV = ROOT / "testdata" / "jvnv"  # emotional acted speech (CC BY-SA 4.0), closer to film dialogue


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return "".join(ch for ch in text if not unicodedata.category(ch).startswith(("P", "Z", "S")))


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def read_16k(path: Path) -> np.ndarray:
    import subprocess
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def load_jvnv(n: int, seed: int) -> list[tuple[np.ndarray, str]]:
    refs = dict(line.rstrip("\n").split("|", 1) for line in open(JVNV / "transcription_no_nv.csv", encoding="utf-8"))
    wavs = sorted(JVNV.glob("*/*.wav"))
    random.Random(seed).shuffle(wavs)
    clips = []
    for w in wavs:
        key = w.stem.split("_", 1)[1]
        if key in refs:
            clips.append((read_16k(w), refs[key]))
        if len(clips) == n:
            break
    return clips


def load_clips(n: int, seed: int, dataset: str = "fleurs") -> list[tuple[np.ndarray, str]]:
    if dataset == "jvnv":
        return load_jvnv(n, seed)
    rows = list(csv.reader(open(FLEURS / "test.tsv", encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE))
    random.Random(seed).shuffle(rows)
    wavs = {p.name: p for p in (FLEURS / "extracted").rglob("*.wav")}
    clips = []
    for r in rows:
        if r[1] in wavs:
            audio, sr = sf.read(wavs[r[1]], dtype="float32")
            assert sr == SR, sr
            clips.append((audio, r[2]))
        if len(clips) == n:
            break
    return clips


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="kotoba-whisper-v2")
    ap.add_argument("--dataset", choices=["fleurs", "jvnv"], default="fleurs")
    ap.add_argument("--language", default="ja")
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--gap", type=float, default=1.5, help="silence between clips, seconds")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--show", type=int, default=5, help="print this many lines as examples")
    args = ap.parse_args()

    clips = load_clips(args.n, args.seed, args.dataset)
    gap = np.zeros(int(args.gap * SR), dtype=np.float32)
    parts, spans, t = [gap], [], args.gap
    for audio, ref in clips:
        spans.append((t, t + len(audio) / SR, ref))
        parts += [audio, gap]
        t += len(audio) / SR + args.gap
    wav = np.concatenate(parts)
    duration = len(wav) / SR
    print(f"{len(clips)} clips joined: {duration / 60:.1f} min of audio")

    t0 = time.monotonic()
    probs = vad.speech_probs(wav)
    regions = vad.regions_from_probs(probs, duration)
    chunks = vad.chunk_regions(regions, probs)
    vad.unload()
    t_vad = time.monotonic() - t0
    print(f"VAD: {len(regions)} regions, {len(chunks)} chunks, {t_vad:.1f} s ({duration / t_vad:.0f}x realtime)")

    engine = asr.create_engine(args.model)
    engine.load()
    t0 = time.monotonic()
    segs, lang = engine.transcribe(wav, chunks, language=args.language)
    t_asr = time.monotonic() - t0
    engine.unload()
    lines = cleanup(segs, lang)
    print(f"ASR: {len(segs)} segments -> {len(lines)} lines, language={lang}, "
          f"{t_asr:.1f} s ({duration / t_asr:.0f}x realtime)")

    # Assign each line to the clip containing its midpoint; score per clip.
    hyp = ["" for _ in spans]
    outside = 0
    for ln in lines:
        mid = (ln.start + ln.end) / 2
        for i, (s, e, _) in enumerate(spans):
            if s - 0.3 <= mid <= e + 0.3:
                hyp[i] += ln.src
                break
        else:
            outside += 1
    errors = sum(edit_distance(normalize(h), normalize(r)) for h, (_, _, r) in zip(hyp, spans))
    total = sum(len(normalize(r)) for _, _, r in spans)
    # Timing: lines whose start/end lie within their clip (±0.3 s)
    in_clip = sum(
        1 for ln in lines
        if any(s - 0.3 <= ln.start and ln.end <= e + 0.3 for s, e, _ in spans)
    )
    print(f"CER: {errors / total:.2%}  ({errors} errors / {total} chars)")
    print(f"Timing: {in_clip}/{len(lines)} lines start and end inside their clip (±0.3 s); "
          f"{outside} lines fall between clips")
    for ln in lines[: args.show]:
        print(f"  {ln.start:8.2f} → {ln.end:8.2f}  {ln.src}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
