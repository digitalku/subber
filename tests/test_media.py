"""Acceptance tests from docs/subberconverter-spec.md, on synthetic media made with ffmpeg.

No user media and no GPU needed: this module only runs ffmpeg/ffprobe.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from app import media

VIDEO = ["-f", "lavfi", "-i", "testsrc=duration={d}:rate=25:size=320x240"]


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def max_volume(path: Path) -> float:
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True, text=True,
    ).stderr
    return float(re.search(r"max_volume: (-?[\d.]+|-inf) dB", out).group(1).replace("-inf", "-200"))


def first_sound(path: Path) -> float:
    """Seconds until the first non-silent sample (end of the leading silence, or 0)."""
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path), "-af", "silencedetect=noise=-50dB:d=0.1", "-f", "null", "-"],
        capture_output=True, text=True,
    ).stderr
    starts = re.findall(r"silence_start: (-?[\d.]+)", out)
    ends = re.findall(r"silence_end: ([\d.]+)", out)
    if starts and abs(float(starts[0])) < 0.01 and ends:
        return float(ends[0])
    return 0.0


@pytest.fixture(scope="session")
def mdir(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("media")

    # 1. stereo MP4 (AAC)
    ff(*[a.format(d=20) for a in VIDEO], "-f", "lavfi", "-i", "sine=frequency=440:duration=20",
       "-ac", "2", "-c:v", "libx264", "-c:a", "aac", str(d / "t1.mp4"))

    # 2. 5.1 MKV with two tracks: eng (tone everywhere), jpn (tone only in FC)
    ff(*[a.format(d=20) for a in VIDEO],
       "-f", "lavfi", "-i", "sine=frequency=440:duration=20",
       "-f", "lavfi", "-i", "sine=frequency=660:duration=20",
       "-filter_complex",
       "[1]pan=5.1(side)|FL=c0|FR=c0|FC=c0|LFE=c0|SL=c0|SR=c0[eng];[2]pan=5.1(side)|FC=c0[jpn]",
       "-map", "0", "-map", "[eng]", "-map", "[jpn]", "-c:v", "libx264", "-c:a", "ac3",
       "-metadata:s:a:0", "language=eng", "-metadata:s:a:1", "language=jpn", str(d / "t2.mkv"))

    # 2b. 5.1 with a silent center and loud other channels
    ff(*[a.format(d=10) for a in VIDEO], "-f", "lavfi", "-i", "sine=frequency=440:duration=10",
       "-filter_complex", "[1]pan=5.1(side)|FL=c0|FR=c0|SL=c0|SR=c0[a]",
       "-map", "0", "-map", "[a]", "-c:v", "libx264", "-c:a", "ac3", str(d / "t2b.mkv"))

    # 2c. Japanese commentary before the real Japanese track
    ff(*[a.format(d=5) for a in VIDEO],
       "-f", "lavfi", "-i", "sine=frequency=300:duration=5", "-f", "lavfi", "-i", "sine=frequency=500:duration=5",
       "-map", "0", "-map", "1", "-map", "2", "-c:v", "libx264", "-c:a", "aac",
       "-metadata:s:a:0", "language=jpn", "-metadata:s:a:0", "title=Director commentary",
       "-metadata:s:a:1", "language=jpn", str(d / "t2c.mkv"))

    # 3. audio delay of 0.5 s, in MKV and in MPEG-TS (non-zero container start)
    ff(*[a.format(d=10) for a in VIDEO], "-itsoffset", "0.5", "-f", "lavfi", "-i", "sine=frequency=1000:duration=9.5",
       "-c:v", "libx264", "-c:a", "aac", str(d / "t3.mkv"))
    ff("-i", str(d / "t3.mkv"), "-c", "copy", str(d / "t3.ts"))

    # 4. audio-only containers
    ff("-f", "lavfi", "-i", "sine=frequency=440:duration=8", "-ac", "2", "-c:a", "aac", str(d / "t4.m4a"))
    ff("-f", "lavfi", "-i", "sine=frequency=440:duration=8", "-ac", "2", "-c:a", "flac", str(d / "t4.mka"))

    # 5. video without audio
    ff(*[a.format(d=3) for a in VIDEO], "-c:v", "libx264", str(d / "t5.mp4"))

    # standard-format checks
    ff("-f", "lavfi", "-i", "sine=duration=3", "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(d / "std.wav"))
    ff("-f", "lavfi", "-i", "sine=duration=3", "-ar", "16000", "-ac", "1", "-sample_fmt", "s16", "-c:a", "flac", str(d / "std.flac"))
    ff("-f", "lavfi", "-i", "sine=duration=3", "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", str(d / "hi.wav"))
    ff("-f", "lavfi", "-i", "sine=duration=3", "-ar", "16000", "-ac", "1", "-c:a", "pcm_f32le", str(d / "float.wav"))
    return d


# ------------------------------------------------------------- acceptance tests

def test_1_stereo_mp4(mdir, tmp_path):
    info = media.probe(mdir / "t1.mp4")
    t = media.pick_track(info)
    assert media.default_channel_mode(t) == "downmix"
    r = media.extract(mdir / "t1.mp4", tmp_path / "t1.subber.flac")
    assert (r.sample_rate, r.channels) == (16000, 1)
    assert abs(r.duration - 20) < 0.2
    assert r.warnings == []
    tags = media.probe(r.path).tags
    assert tags["SUBBER_SOURCE_FILENAME"] == "t1.mp4"
    assert tags["SUBBER_CHANNEL_MODE"] == "downmix"
    assert media.is_standard_audio(media.probe(r.path))


def test_2_surround_two_tracks(mdir, tmp_path):
    info = media.probe(mdir / "t2.mkv")
    t = media.pick_track(info)
    assert t.language == "jpn" and t.channels == 6 and t.has_center
    assert media.default_channel_mode(t) == "center"
    r = media.extract(mdir / "t2.mkv", tmp_path / "t2.subber.flac")
    tags = media.probe(r.path).tags
    assert tags["SUBBER_TRACK_INDEX"] == str(t.index)
    assert tags["SUBBER_TRACK_LANGUAGE"] == "jpn"
    assert tags["SUBBER_CHANNEL_MODE"] == "center"
    assert max_volume(r.path) > -20  # the FC tone came through


def test_2b_center_really_takes_fc(mdir, tmp_path):
    center = media.extract(mdir / "t2b.mkv", tmp_path / "c.flac", channel_mode="center")
    downmix = media.extract(mdir / "t2b.mkv", tmp_path / "d.flac", channel_mode="downmix")
    assert max_volume(center.path) < -60
    assert max_volume(downmix.path) > -20


def test_2c_commentary_skipped(mdir):
    info = media.probe(mdir / "t2c.mkv")
    assert media.pick_track(info).title == ""
    assert len(media.japanese_candidates(info)) == 1


@pytest.mark.parametrize("name", ["t3.mkv", "t3.ts"])
def test_3_audio_delay(mdir, tmp_path, name):
    r = media.extract(mdir / name, tmp_path / "t3.subber.flac")
    # AAC priming (1024 samples at 44.1 kHz = 23 ms) makes the stream start ~477 ms.
    assert 450 <= r.offset_ms <= 510
    assert abs(first_sound(r.path) - 0.5) < 0.03
    assert abs(r.duration - 10) < 0.1


def test_3_source_mode_keeps_rate(mdir, tmp_path):
    r = media.extract(mdir / "t3.mkv", tmp_path / "src.flac", mode="source")
    assert r.sample_rate == 44100 and r.channels == 1
    assert abs(first_sound(r.path) - 0.5) < 0.03


@pytest.mark.parametrize("name", ["t4.m4a", "t4.mka"])
def test_4_audio_only(mdir, tmp_path, name):
    r = media.extract(mdir / name, tmp_path / "t4.subber.flac")
    assert abs(r.duration - 8) < 0.1
    assert first_sound(r.path) == 0.0


def test_5_no_audio(mdir, tmp_path):
    out = tmp_path / "t5.subber.flac"
    with pytest.raises(media.MediaError, match="no audio"):
        media.extract(mdir / "t5.mp4", out)
    assert not out.exists()


def test_6_no_silent_overwrite(mdir, tmp_path):
    out = tmp_path / "t1.subber.flac"
    out.write_bytes(b"keep me")
    with pytest.raises(FileExistsError):
        media.extract(mdir / "t1.mp4", out)
    assert out.read_bytes() == b"keep me"
    media.extract(mdir / "t1.mp4", out, overwrite=True)
    assert media.probe(out).tracks[0].codec == "flac"


# ------------------------------------------------------------- other rules

def test_standard_audio_detection(mdir):
    assert media.is_standard_audio(media.probe(mdir / "std.wav"))
    assert media.is_standard_audio(media.probe(mdir / "std.flac"))
    assert not media.is_standard_audio(media.probe(mdir / "hi.wav"))
    assert not media.is_standard_audio(media.probe(mdir / "float.wav"))
    assert not media.is_standard_audio(media.probe(mdir / "t4.m4a"))
    assert not media.is_standard_audio(media.probe(mdir / "t1.mp4"))


def test_center_refused_without_fc(mdir, tmp_path):
    with pytest.raises(media.MediaError, match="no center"):
        media.extract(mdir / "t1.mp4", tmp_path / "x.flac", channel_mode="center")
