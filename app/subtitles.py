"""Subtitle lines: cleanup after ASR, and SRT/VTT writers."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass


@dataclass
class Line:
    start: float
    end: float
    src: str              # original-language text (Japanese, English, ...)
    tr: str = ""          # translation (empty until translated)
    italic: bool = False  # whole line in italics (from an imported subtitle file)
    pos: str = ""         # "an8" = top of the screen (from an imported subtitle file)

    def to_dict(self) -> dict:
        return asdict(self)


MIN_DURATION = 5 / 6      # 0.83 s
MAX_DURATION = 7.0
MIN_GAP = 2 / 24          # 83 ms
# Max characters per subtitle (2 lines). CJK scripts are denser than Latin ones.
MAX_CHARS = {"ja": 32, "zh": 32, "ko": 32}
MAX_CHARS_DEFAULT = 84    # 2 lines x 42

_SENTENCE_END = re.compile(r"(?<=[。！？…])|(?<=[.!?])\s+")
_SPACES = re.compile(r"\s+")


def clean_text(text: str) -> str:
    return _SPACES.sub(" ", text).strip()


def _split_text(text: str) -> list[str]:
    """Split at sentence ends; keep pieces of at least a few characters together."""
    parts = [p for p in _SENTENCE_END.split(text) if p.strip()]
    out: list[str] = []
    for p in parts:
        if out and len(p.strip()) < 4:
            out[-1] += (" " + p) if p[:1].isascii() else p
        else:
            out.append(p)
    return [p.strip() for p in out]


_CLAUSE = "、，,;；:："
_PARTICLES = "はがをにでとものへやねよ"


def _split_long(text: str, max_chars: int) -> list[str]:
    """Split text longer than max_chars into halves at the most natural point near the middle:
    a clause mark (、 ,), then a space, then (CJK) after a particle; never inside a word if avoidable."""
    if len(text) <= max_chars:
        return [text]
    mid = len(text) / 2
    best = None
    for rank, ok in enumerate((
        lambda i: text[i - 1] in _CLAUSE,
        lambda i: text[i] == " ",
        lambda i: text[i - 1] in _PARTICLES and not text[i].isascii(),
    )):
        cands = [i for i in range(2, len(text) - 1) if ok(i)]
        # accept a candidate only if both halves stay reasonably balanced
        cands = [i for i in cands if abs(i - mid) <= len(text) * 0.3]
        if cands:
            best = min(cands, key=lambda i: abs(i - mid))
            break
    if best is None:
        best = round(mid)
    a, b = text[:best].strip(), text[best:].strip()
    return _split_long(a, max_chars) + _split_long(b, max_chars)


def cleanup(segments: list[dict], language: str = "ja") -> list[Line]:
    """ASR segments ({start, end, text}) -> subtitle lines.

    - drops empty segments
    - splits long segments at sentence ends, timing split by character count
    - stretches very short lines up to MIN_DURATION when the next line allows it
    """
    max_chars = MAX_CHARS.get(language, MAX_CHARS_DEFAULT)
    lines: list[Line] = []
    for seg in segments:
        text = clean_text(seg["text"])
        if not text:
            continue
        start, end = float(seg["start"]), float(seg["end"])
        if end <= start:
            end = start + MIN_DURATION
        parts = _split_text(text) if (len(text) > max_chars or end - start > MAX_DURATION) else [text]
        parts = [q for p in parts for q in _split_long(p, max_chars)]
        if len(parts) <= 1:
            lines.append(Line(start, end, text))
            continue
        total = sum(len(p) for p in parts)
        t = start
        for p in parts:
            d = (end - start) * len(p) / total
            lines.append(Line(t, t + d, p))
            t += d

    lines.sort(key=lambda l: l.start)
    for i, ln in enumerate(lines):
        nxt = lines[i + 1].start - MIN_GAP if i + 1 < len(lines) else float("inf")
        if ln.end - ln.start < MIN_DURATION:
            ln.end = min(ln.start + MIN_DURATION, max(ln.end, nxt))
        if ln.end > nxt:
            ln.end = max(ln.start + 0.1, nxt)
        ln.start, ln.end = round(ln.start, 3), round(ln.end, 3)
    return lines


def _ts(sec: float, sep: str) -> str:
    ms = max(0, round(sec * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


LINE_CHARS = {"ja": 16, "zh": 16, "ko": 16}
LINE_CHARS_DEFAULT = 42


def wrap(text: str, language: str = "") -> str:
    """Break a subtitle text into at most two balanced rows (Netflix style) if it is too long
    for one row. Existing line breaks are kept."""
    if "\n" in text:
        return text
    limit = LINE_CHARS.get(language, LINE_CHARS_DEFAULT)
    if len(text) <= limit:
        return text
    mid = len(text) / 2
    if language in LINE_CHARS:
        cands = [i for i in range(1, len(text)) if text[i - 1] in _CLAUSE + "。！？!?"] or \
                [i for i in range(1, len(text)) if text[i - 1] in _PARTICLES]
    else:
        cands = [i for i, c in enumerate(text) if c == " "]
    if not cands:
        return text
    i = min(cands, key=lambda i: abs(i - mid))
    return text[:i].rstrip() + "\n" + text[i:].lstrip()


def _texts(line: Line, content: str, src_lang: str = "", tr_lang: str = "") -> list[str]:
    src = line.src
    tr = wrap(line.tr, tr_lang) if line.tr else ""
    if content == "src":
        return [src]
    if content == "tr":
        return [tr or src]
    return [t for t in (src, tr) if t]  # bilingual: original first


def _styled(line: Line, rows: list[str], srt: bool) -> str:
    text = "\n".join(rows)
    if line.italic:
        text = f"<i>{text}</i>"
    if line.pos == "an8" and srt:
        text = "{\\an8}" + text
    return text


def to_srt(lines: list[Line], content: str = "src", src_lang: str = "", tr_lang: str = "") -> str:
    out = []
    for i, ln in enumerate(lines, 1):
        body = _styled(ln, _texts(ln, content, src_lang, tr_lang), srt=True)
        out.append(f"{i}\n{_ts(ln.start, ',')} --> {_ts(ln.end, ',')}\n{body}\n")
    return "\n".join(out)


def to_vtt(lines: list[Line], content: str = "src", src_lang: str = "", tr_lang: str = "") -> str:
    out = ["WEBVTT\n"]
    for ln in lines:
        settings = " line:0" if ln.pos == "an8" else ""
        body = _styled(ln, _texts(ln, content, src_lang, tr_lang), srt=False)
        out.append(f"{_ts(ln.start, '.')} --> {_ts(ln.end, '.')}{settings}\n{body}\n")
    return "\n".join(out)
