"""Audio probing and extraction with ffmpeg/ffprobe.

Implements the rules in docs/subberconverter-spec.md (track pick, channel mode,
timeline offset, output format, metadata tags, validation) so Subber's own
extraction and SubberConverter produce identical files.

ffmpeg decodes on the CPU; that is expected and fine (no AI work here).
"""

from __future__ import annotations

import datetime as _dt
import functools
import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__

SUBBER_FORMAT = "1"
STANDARD_RATE = 16000
LANGUAGE_TAGS = {"ja": {"jpn", "ja"}, "en": {"eng", "en"}, "id": {"ind", "id"}}
JAPANESE_TAGS = LANGUAGE_TAGS["ja"]
CHANNEL_MODES = ("center", "downmix", "left", "right")
OUTPUT_MODES = ("standard", "source")

# Fallback when a stream reports no channel_layout: ffmpeg's default layout per channel count.
_DEFAULT_LAYOUT = {1: "mono", 2: "stereo", 3: "2.1", 4: "4.0", 5: "5.0(side)", 6: "5.1(side)", 7: "6.1", 8: "7.1"}


class MediaError(RuntimeError):
    pass


@dataclass
class AudioTrack:
    index: int                 # absolute stream index (for -map 0:<index>)
    codec: str
    channels: int
    layout: str
    sample_rate: int
    language: str              # "und" when missing
    title: str
    default: bool
    start_time: float          # seconds, stream start

    @property
    def has_center(self) -> bool:
        return self.channels >= 3 and "FC" in _layout_channels(self.layout)

    @property
    def is_commentary(self) -> bool:
        return "commentary" in self.title.lower()

    @property
    def is_japanese(self) -> bool:
        return self.matches("ja")

    def matches(self, language: str) -> bool:
        """language: ISO 639-1 code (ja, en, ...); tracks use 639-2 (jpn, eng) or 639-1 tags."""
        return self.language.lower() in LANGUAGE_TAGS.get(language, {language})


@dataclass
class MediaInfo:
    path: Path
    format_name: str
    start_time: float          # container start (timeline origin)
    duration: float
    has_video: bool
    tracks: list[AudioTrack]
    tags: dict[str, str] = field(default_factory=dict)  # format tags, keys upper-cased

    @property
    def is_converter_file(self) -> bool:
        return "SUBBER_FORMAT" in self.tags

    def track(self, index: int) -> AudioTrack:
        for t in self.tracks:
            if t.index == index:
                return t
        raise MediaError(f"No audio stream with index {index}")


# ---------------------------------------------------------------- probing

def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


@functools.lru_cache(maxsize=1)
def _layout_table() -> dict[str, tuple[str, ...]]:
    """Standard layout name -> channel names, read from `ffmpeg -layouts`."""
    out = _run(["ffmpeg", "-hide_banner", "-layouts"]).stdout
    table: dict[str, tuple[str, ...]] = {}
    started = False
    for line in out.splitlines():
        if line.startswith("Standard channel layouts"):
            started = True
            continue
        parts = line.split()
        if started and len(parts) == 2 and parts[0] != "NAME":
            table[parts[0]] = tuple(parts[1].split("+"))
    return table


def _layout_channels(layout: str) -> tuple[str, ...]:
    return _layout_table().get(layout, ())


def _float(v, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def probe(path: str | Path) -> MediaInfo:
    path = Path(path)
    if not path.is_file():
        raise MediaError(f"File not found: {path}")
    r = _run(["ffprobe", "-v", "error", "-of", "json", "-show_format", "-show_streams", str(path)])
    if r.returncode != 0:
        raise MediaError(f"ffprobe could not read {path.name}: {r.stderr.strip()}")
    data = json.loads(r.stdout)
    fmt = data.get("format", {})
    streams = data.get("streams", [])

    tracks = []
    for s in streams:
        if s.get("codec_type") != "audio":
            continue
        tags = {k.lower(): v for k, v in (s.get("tags") or {}).items()}
        channels = int(s.get("channels") or 0)
        layout = s.get("channel_layout") or _DEFAULT_LAYOUT.get(channels, "")
        tracks.append(AudioTrack(
            index=int(s["index"]),
            codec=s.get("codec_name", ""),
            channels=channels,
            layout=layout,
            sample_rate=int(_float(s.get("sample_rate"))),
            language=tags.get("language") or "und",
            title=tags.get("title") or "",
            default=bool((s.get("disposition") or {}).get("default")),
            start_time=_float(s.get("start_time")),
        ))

    has_video = any(
        s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")
        for s in streams
    )
    return MediaInfo(
        path=path,
        format_name=fmt.get("format_name", ""),
        start_time=_float(fmt.get("start_time")),
        duration=_float(fmt.get("duration")),
        has_video=has_video,
        tracks=tracks,
        tags={k.upper(): v for k, v in (fmt.get("tags") or {}).items()},
    )


# ---------------------------------------------------------------- decisions

def pick_track(info: MediaInfo, language: str = "ja") -> AudioTrack:
    """Spec order: first non-commentary track in the source language (Japanese by default),
    else the default track, else the first one."""
    if not info.tracks:
        raise MediaError(f"{info.path.name} has no audio track")
    for t in candidates(info, language):
        return t
    for t in info.tracks:
        if t.default:
            return t
    return info.tracks[0]


def candidates(info: MediaInfo, language: str = "ja") -> list[AudioTrack]:
    """Non-commentary tracks in the language; more than one means the user should choose."""
    return [t for t in info.tracks if t.matches(language) and not t.is_commentary]


def japanese_candidates(info: MediaInfo) -> list[AudioTrack]:
    return candidates(info, "ja")


def default_channel_mode(track: AudioTrack) -> str:
    return "center" if track.has_center else "downmix"


def timeline_offset(info: MediaInfo, track: AudioTrack) -> float:
    """Seconds of silence needed before the track so it lines up with the container start."""
    return max(0.0, track.start_time - info.start_time)


def is_standard_audio(info: MediaInfo) -> bool:
    """True if the file can go to ASR without conversion (16-bit 16 kHz mono WAV PCM or FLAC)."""
    if info.has_video or len(info.tracks) != 1:
        return False
    t = info.tracks[0]
    if t.sample_rate != STANDARD_RATE or t.channels != 1:
        return False
    fmt = info.format_name.split(",")
    if t.codec == "pcm_s16le" and "wav" in fmt:
        return True
    if t.codec == "flac" and "flac" in fmt:
        return _flac_is_16bit(info.path, t.index)
    return False


def _flac_is_16bit(path: Path, index: int) -> bool:
    r = _run(["ffprobe", "-v", "error", "-select_streams", str(index),
              "-show_entries", "stream=sample_fmt,bits_per_raw_sample", "-of", "json", str(path)])
    try:
        s = json.loads(r.stdout)["streams"][0]
    except (ValueError, KeyError, IndexError):
        return False
    return s.get("sample_fmt") == "s16" or str(s.get("bits_per_raw_sample")) == "16"


# ---------------------------------------------------------------- extraction

def build_filter(track: AudioTrack, channel_mode: str, mode: str, offset_samples: int) -> tuple[str, int, int]:
    """Return (filtergraph, output sample rate, output channels)."""
    if channel_mode not in CHANNEL_MODES:
        raise MediaError(f"Unknown channel mode: {channel_mode}")
    if mode not in OUTPUT_MODES:
        raise MediaError(f"Unknown output mode: {mode}")
    if channel_mode == "center" and not track.has_center:
        raise MediaError(f"Track {track.index} ({track.layout or track.channels}) has no center channel")
    if channel_mode in ("left", "right") and track.channels < 2:
        raise MediaError(f"Track {track.index} is mono; left/right need at least two channels")

    steps: list[str] = []
    out_channels = 1
    if channel_mode == "center":
        steps.append("pan=mono|c0=FC")
    elif channel_mode == "left":
        steps.append("pan=mono|c0=FL")
    elif channel_mode == "right":
        steps.append("pan=mono|c0=FR")
    else:  # downmix
        if mode == "source" and track.channels >= 2:
            steps.append("aformat=channel_layouts=stereo")
            out_channels = 2
        else:
            steps.append("aformat=channel_layouts=mono")

    rate = STANDARD_RATE if mode == "standard" else track.sample_rate
    if mode == "standard":
        steps.append(f"aresample={STANDARD_RATE}")
    if offset_samples > 0:
        steps.append(f"adelay=delays={offset_samples}S:all=1")
    return ",".join(steps), rate, out_channels


@dataclass
class ExtractResult:
    path: Path
    sample_rate: int
    channels: int
    offset_ms: float
    duration: float
    size: int
    warnings: list[str]


def extract(
    src: str | Path,
    dst: str | Path,
    *,
    track_index: int | None = None,
    channel_mode: str | None = None,
    mode: str = "standard",
    overwrite: bool = False,
    tool: str | None = None,
) -> ExtractResult:
    """Extract one audio track to FLAC following the spec, then validate the result."""
    src, dst = Path(src), Path(dst)
    if dst.exists() and not overwrite:
        raise FileExistsError(f"{dst} already exists")
    info = probe(src)
    track = info.track(track_index) if track_index is not None else pick_track(info)
    channel_mode = channel_mode or default_channel_mode(track)

    offset = timeline_offset(info, track)
    out_rate = STANDARD_RATE if mode == "standard" else track.sample_rate
    offset_samples = round(offset * out_rate)
    graph, rate, channels = build_filter(track, channel_mode, mode, offset_samples)
    offset_ms = offset_samples * 1000 / out_rate

    tags = {
        "SUBBER_FORMAT": SUBBER_FORMAT,
        "SUBBER_MODE": mode,
        "SUBBER_SOURCE_FILENAME": src.name,
        "SUBBER_SOURCE_DURATION": f"{info.duration:.3f}",
        "SUBBER_TRACK_INDEX": str(track.index),
        "SUBBER_TRACK_LANGUAGE": track.language,
        "SUBBER_TRACK_TITLE": track.title,
        "SUBBER_TRACK_CODEC": track.codec,
        "SUBBER_TRACK_LAYOUT": track.layout,
        "SUBBER_CHANNEL_MODE": channel_mode,
        "SUBBER_OFFSET_MS": f"{offset_ms:.3f}",
        "SUBBER_CONVERTER": tool or f"subber {__version__}",
        "SUBBER_CREATED": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    }

    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".part")
    cmd = [
        "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
        "-i", str(src),
        "-map", f"0:{track.index}", "-vn", "-sn", "-dn", "-map_metadata", "-1",
        "-af", graph,
        "-ar", str(rate), "-ac", str(channels), "-sample_fmt", "s16", "-c:a", "flac",
    ]
    for k, v in tags.items():
        cmd += ["-metadata", f"{k}={v}"]
    cmd += ["-f", "flac", str(tmp)]

    r = _run(cmd)
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise MediaError(f"ffmpeg failed: {r.stderr.strip()[-2000:]}")
    tmp.replace(dst)

    warnings = validate(dst, rate=rate, channels=channels, source_duration=info.duration)
    out = probe(dst)
    return ExtractResult(dst, rate, channels, offset_ms, out.duration, dst.stat().st_size, warnings)


REQUIRED_TAGS = (
    "SUBBER_FORMAT", "SUBBER_MODE", "SUBBER_SOURCE_FILENAME", "SUBBER_SOURCE_DURATION",
    "SUBBER_TRACK_INDEX", "SUBBER_TRACK_LANGUAGE", "SUBBER_TRACK_CODEC", "SUBBER_TRACK_LAYOUT",
    "SUBBER_CHANNEL_MODE", "SUBBER_OFFSET_MS", "SUBBER_CONVERTER", "SUBBER_CREATED",
)  # SUBBER_TRACK_TITLE may be empty, and ffmpeg drops empty tags.


def validate(path: Path, *, rate: int, channels: int, source_duration: float) -> list[str]:
    """Raise MediaError on a broken output; return warnings for soft problems."""
    info = probe(path)
    if len(info.tracks) != 1:
        raise MediaError("Output must have exactly one audio stream")
    t = info.tracks[0]
    if t.codec != "flac" or t.sample_rate != rate or t.channels != channels:
        raise MediaError(f"Output is {t.codec} {t.sample_rate} Hz {t.channels} ch, expected flac {rate} Hz {channels} ch")
    if not _flac_is_16bit(path, t.index):
        raise MediaError("Output is not 16-bit")
    missing = [k for k in REQUIRED_TAGS if k not in info.tags]
    if missing:
        raise MediaError(f"Output is missing tags: {', '.join(missing)}")
    warnings = []
    if source_duration and abs(info.duration - source_duration) > 2.0:
        warnings.append(
            f"Audio is {info.duration:.1f} s but the source is {source_duration:.1f} s "
            "(the audio track may simply be shorter than the video)."
        )
    return warnings
