"""Translation logic with a fake llama-server (no model needed)."""

import json

from app import mt
from app.mt.translate import TranslateOptions, Translator, _split_ranges, _rules
from app.subtitles import Line


def test_split_ranges_cover_everything_in_batch_multiples():
    for n in (1, 5, 24, 25, 100, 1501):
        parts = _split_ranges(n, 4, 24)
        assert parts[0][0] == 0 and parts[-1][1] == n
        assert all(a[1] == b[0] for a, b in zip(parts, parts[1:]))
        assert all((hi - lo) % 24 == 0 for lo, hi in parts[:-1])
        assert len(parts) <= 4


def test_rules_follow_options():
    r = " ".join(_rules(TranslateOptions(target="id")))
    assert "Pak" in r and "bangsat" in r and "gue/lo" in r
    r = " ".join(_rules(TranslateOptions(target="id", honorifics="keep", profanity="soften")))
    assert "Tanaka-san" in r and "Tone down" in r and "bangsat" not in r
    r = " ".join(_rules(TranslateOptions(target="en", style_note="Keep it British")))
    assert "Keep it British" in r and "gue/lo" not in r


class FakeServer:
    """Answers like llama-server would, translating by a lookup table; the first answer is a refusal."""

    def __init__(self):
        self.calls = 0

    def chat(self, messages, *, schema, sampling, max_tokens):
        self.calls += 1
        content = messages[-1]["content"]
        src = json.loads(content[content.rindex("{"):] if "[Source Text]" in content
                         else content.split("Lines to translate:\n", 1)[1].split("\n\nLimits", 1)[0])
        if self.calls == 1:
            return json.dumps({k: "I'm sorry, but I can't help with that." for k in src})
        return json.dumps({k: f"ID:{v}" for k, v in src.items()})


def test_translate_retries_refusals_and_keeps_line_count():
    for model in (mt.get_model("gemma-4-31b"), mt.get_model("hy-mt3-7b")):
        t = Translator(model)
        t.server = FakeServer()
        lines = [Line(i, i + 1, f"行{i}") for i in range(60)]
        done = [None] * 60
        saves = []
        out = t.translate(lines, TranslateOptions(target="id", source="ja"), done, lambda d: saves.append(1))
        assert out == [f"ID:行{i}" for i in range(60)]
        assert saves and t.server.calls >= 3


def test_translate_resumes_from_saved_lines():
    t = Translator(mt.get_model("gemma-4-31b"))
    t.server = FakeServer()
    t.server.calls = 1  # no refusal this time
    lines = [Line(i, i + 1, f"行{i}") for i in range(30)]
    done = [f"old{i}" for i in range(24)] + [None] * 6
    out = t.translate(lines, TranslateOptions(target="id"), done)
    assert out[:24] == [f"old{i}" for i in range(24)] and out[24:] == [f"ID:行{i}" for i in range(24, 30)]
    assert t.server.calls == 2  # only the unfinished batch was sent
