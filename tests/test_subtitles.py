from app.subtitles import cleanup, to_srt, _split_long


def test_long_japanese_sentence_is_split_at_comma():
    text = "貿易拠点を設立したスペイン人物業績賞によって、カサドランパと名付けられました。"
    parts = _split_long(text, 32)
    assert parts == ["貿易拠点を設立したスペイン人物業績賞によって、", "カサドランパと名付けられました。"]


def test_long_sentence_without_commas_splits_after_particle():
    text = "東大中国には事態さを示すと個人の方法があり中国史における核残大会または"
    parts = _split_long(text, 32)
    assert len(parts) == 2 and all(len(p) <= 32 for p in parts)
    assert parts[0][-1] in "はがをにでとものへやねよ"


def test_english_splits_at_space():
    text = "This is a rather long English sentence that certainly goes past the limit of the line"
    parts = _split_long(text, 42)
    assert all(len(p) <= 42 for p in parts) and " ".join(parts) == text


def test_cleanup_limits_and_timing():
    segs = [{"start": 1.0, "end": 9.0, "text": "貿易拠点を設立したスペイン人物業績賞によって、カサドランパと名付けられました。"},
            {"start": 9.05, "end": 9.2, "text": "はい"}]
    lines = cleanup(segs, "ja")
    assert all(len(l.src) <= 32 for l in lines)
    assert lines[0].start == 1.0 and abs(lines[1].start - lines[0].end - 2 / 24) < 2e-3  # min gap
    for a, b in zip(lines, lines[1:]):
        assert b.start >= a.end
    assert lines[-1].end - lines[-1].start >= 5 / 6 - 1e-3  # rounded to ms
    srt = to_srt(lines)
    assert srt.startswith("1\n00:00:01,000 --> ")
