from app import subformats
from app.subtitles import Line, to_srt, to_vtt

SRT = """1
00:00:01,000 --> 00:00:02,500
<i>おい、待てよ！</i>

2
00:00:03,000 --> 00:00:05,250
{\\an8}田中さん、
どこへ行くの？

3
00:01:00,5 --> 00:01:02,000
- 行くぞ。
- うん。
"""


def test_srt_shift_jis():
    lines, enc = subformats.parse(SRT.encode("cp932"), "film.srt")
    assert enc == "cp932"
    assert [l.src for l in lines] == ["おい、待てよ！", "田中さん、\nどこへ行くの？", "- 行くぞ。\n- うん。"]
    assert lines[0].italic and not lines[1].italic
    assert lines[1].pos == "an8"
    assert (lines[0].start, lines[0].end) == (1.0, 2.5)
    assert lines[2].start == 60.5
    assert subformats.guess_language(lines) == "ja"


def test_srt_utf8_bom_crlf():
    data = b"\xef\xbb\xbf" + SRT.replace("\n", "\r\n").encode("utf-8")
    lines, enc = subformats.parse(data, "film.srt")
    assert enc == "utf-8-sig" and len(lines) == 3


def test_vtt():
    vtt = """WEBVTT

NOTE a comment

intro
00:01.000 --> 00:03.000 align:start
<v Tom>Where are you going?</v>

00:00:04.000 --> 00:00:06.000
I don't know. <b>Maybe</b> home.
"""
    lines, _ = subformats.parse(vtt.encode(), "x.vtt")
    assert [l.src for l in lines] == ["Where are you going?", "I don't know. Maybe home."]
    assert subformats.guess_language(lines) == "en"


def test_ass():
    ass = r"""[Script Info]
Title: test

[V4+ Styles]
Format: Name, Fontname
Style: Default,Arial

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:01.00,0:00:02.50,Default,,0,0,0,,{\i1}Hello, there.{\i0}
Dialogue: 0,0:00:03.00,0:00:04.00,Default,,0,0,0,,{\an8}Top line\Nsecond row
Dialogue: 0,0:00:05.00,0:00:06.00,Sign,,0,0,0,,{\p1}m 0 0 l 100 0 100 100{\p0}
Comment: 0,0:00:07.00,0:00:08.00,Default,,0,0,0,,not shown
"""
    lines, _ = subformats.parse(ass.encode(), "x.ass")
    assert [l.src for l in lines] == ["Hello, there.", "Top line\nsecond row"]
    assert lines[0].italic and lines[1].pos == "an8"


def test_empty_file_is_rejected():
    import pytest
    with pytest.raises(subformats.SubtitleError):
        subformats.parse(b"just some text", "x.srt")


def test_export_keeps_style_and_wraps_translation():
    lines = [Line(1, 2.5, "おい、待てよ！", "Hei, tunggu dulu! Kamu mau pergi ke mana malam-malam begini?", italic=True, pos="an8")]
    srt = to_srt(lines, "tr", "ja", "id")
    assert "{\\an8}<i>Hei, tunggu dulu! Kamu mau pergi\nke mana malam-malam begini?</i>" in srt
    vtt = to_vtt(lines, "both", "ja", "id")
    assert "line:0" in vtt and "<i>おい、待てよ！\nHei, tunggu dulu!" in vtt


def test_indonesian_guess():
    lines = [Line(0, 1, "Aku tidak tahu apa yang kamu mau."), Line(1, 2, "Itu bukan urusan saya.")]
    assert subformats.guess_language(lines) == "id"
