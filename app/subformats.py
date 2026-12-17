"""Read existing subtitle files (SRT, WebVTT, ASS/SSA) into subtitle lines.

- Encoding: BOM (UTF-8/UTF-16), else UTF-8, else Shift-JIS (cp932, common for old Japanese
  subtitles), else GB18030, else cp1252.
- Formatting: whole-line italics and a top position ({\\an8}) survive as Line.italic / Line.pos
  so the translation is exported the same way. Other inline tags are removed from the text.
- Line breaks inside a cue are kept as "\\n" (a dialogue dash pair needs them).
"""

from __future__ import annotations

import re
from pathlib import Path

from .subtitles import Line

EXTENSIONS = {".srt", ".vtt", ".ass", ".ssa"}


class SubtitleError(ValueError):
    pass


def is_subtitle_file(name: str) -> bool:
    return Path(name).suffix.lower() in EXTENSIONS


# ---------------------------------------------------------------- encoding

def decode(data: bytes) -> tuple[str, str]:
    """Return (text, encoding name)."""
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace"), "utf-8-sig"
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16"), "utf-16"
    for enc in ("utf-8", "cp932", "gb18030"):
        try:
            text = data.decode(enc)
        except UnicodeDecodeError:
            continue
        # cp932/gb18030 decode much Latin-1 text "successfully"; only accept them for CJK text
        if enc == "utf-8" or _cjk_ratio(text) > 0.2:
            return text, enc
    return data.decode("cp1252", errors="replace"), "cp1252"


def _cjk_ratio(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for c in letters if "\u3040" <= c <= "\u9fff" or "\uac00" <= c <= "\ud7af") / len(letters)


# ---------------------------------------------------------------- parsing

_TIME = r"(?:(\d+):)?(\d{1,2}):(\d{1,2})[,.](\d{1,3})"
_CUE = re.compile(_TIME + r"\s*-->\s*" + _TIME)
_HTML_TAG = re.compile(r"</?(?:i|b|u|s|font|c|v|lang|ruby|rt)(?:[ .][^>]*)?>", re.I)
_ASS_TAG = re.compile(r"\{[^}]*\}")


def _seconds(h, m, s, ms) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def _clean(raw: str) -> tuple[str, bool, str]:
    """Inline-formatted cue text -> (plain text, italic, pos)."""
    pos = ""
    m = re.search(r"\\an(\d)", raw)
    if m and m.group(1) in "789":
        pos = "an8"
    stripped = raw.strip()
    italic = bool(re.fullmatch(r"(?:\{[^}]*\})*\s*<i>.*</i>\s*", stripped, re.S | re.I)) or \
        bool(re.match(r"(?:\{[^}]*\})*\{[^}]*\\i1[^}]*\}", stripped))
    text = _ASS_TAG.sub("", _HTML_TAG.sub("", raw))
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&nbsp;", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    return "\n".join(ln for ln in lines if ln), italic, pos


def parse_srt_or_vtt(text: str) -> list[Line]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    out: list[Line] = []
    for block in re.split(r"\n\s*\n", text):
        rows = block.strip("\n").split("\n")
        for i, row in enumerate(rows):
            m = _CUE.search(row)
            if m:
                body = "\n".join(rows[i + 1:])
                src, italic, pos = _clean(body)
                if src:
                    out.append(Line(_seconds(*m.groups()[:4]), _seconds(*m.groups()[4:]), src,
                                    italic=italic, pos=pos))
                break
    return out


def parse_ass(text: str) -> list[Line]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    fields: list[str] | None = None
    in_events = False
    out: list[Line] = []
    for row in text.split("\n"):
        s = row.strip()
        if s.startswith("["):
            in_events = s.lower() == "[events]"
            continue
        if not in_events:
            continue
        if s.lower().startswith("format:"):
            fields = [f.strip().lower() for f in s.split(":", 1)[1].split(",")]
        elif s.lower().startswith("dialogue:") and fields:
            values = s.split(":", 1)[1].split(",", len(fields) - 1)
            if len(values) != len(fields):
                continue
            d = dict(zip(fields, values))
            raw = d.get("text", "")
            if re.search(r"\\p[1-9]", raw):  # vector drawing, not dialogue
                continue
            raw = raw.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
            src, italic, pos = _clean(raw)
            ts = re.compile(r"(\d+):(\d{2}):(\d{2})[.](\d{1,3})")
            a, b = ts.fullmatch(d.get("start", "").strip()), ts.fullmatch(d.get("end", "").strip())
            if src and a and b:
                out.append(Line(_seconds(*a.groups()), _seconds(*b.groups()), src, italic=italic, pos=pos))
    return out


def parse(data: bytes, name: str) -> tuple[list[Line], str]:
    """Return (lines sorted by start, encoding)."""
    text, enc = decode(data)
    ext = Path(name).suffix.lower()
    lines = parse_ass(text) if ext in (".ass", ".ssa") else parse_srt_or_vtt(text)
    if not lines:
        raise SubtitleError("No subtitle lines found in this file.")
    lines.sort(key=lambda l: (l.start, l.end))
    for ln in lines:
        ln.start, ln.end = round(ln.start, 3), round(max(ln.end, ln.start), 3)
    return lines, enc


# ---------------------------------------------------------------- language guess

_EN = set("the you i to a and it is that of what in me this we don't i'm be your have not are no do it's".split())
_ID = set("yang aku kamu tidak ini itu dan di ke apa ada saya dia kita tak sudah akan bisa untuk dengan".split())


def guess_language(lines: list[Line]) -> str:
    """Rough guess from the text: script for CJK/Korean/Cyrillic/Thai/Arabic, stopwords for en/id."""
    text = " ".join(ln.src for ln in lines[:400])
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "und"
    def share(lo: str, hi: str) -> float:
        return sum(1 for c in letters if lo <= c <= hi) / len(letters)
    if share("\u3040", "\u30ff") > 0.05:
        return "ja"
    if share("\uac00", "\ud7af") > 0.2:
        return "ko"
    if share("\u4e00", "\u9fff") > 0.3:
        return "zh"
    if share("\u0400", "\u04ff") > 0.3:
        return "ru"
    if share("\u0e00", "\u0e7f") > 0.3:
        return "th"
    if share("\u0600", "\u06ff") > 0.3:
        return "ar"
    words = re.findall(r"[a-z']+", text.lower())
    en, idn = sum(w in _EN for w in words), sum(w in _ID for w in words)
    if words and max(en, idn) / len(words) > 0.08:
        return "en" if en >= idn else "id"
    return "und"
