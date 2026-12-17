"""Translate subtitle lines with a local LLM (llama-server).

- Lines go in batches with surrounding context: the previous lines with their translations
  and a few following lines, so pronouns, sentence pieces and tone carry over.
- Output is constrained by a JSON schema with exactly one key per line, so a batch can never
  come back with merged, split or missing lines.
- Each batch is checked for refusals, empty or untranslated lines; a bad batch is retried,
  then split into smaller batches.
- A file is cut into `parallel` contiguous parts that are translated at the same time
  (llama-server slots); each part keeps its own running context.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable

from ..subtitles import Line
from . import MtModel, language_name
from .llama import LlamaServer

log = logging.getLogger("subber.translate")

BATCH = 24
CONTEXT_BEFORE = 8
CONTEXT_AFTER = 4
CPS = {"id": 17, "en": 20}  # reading speed for the "condense" option


@dataclass
class TranslateOptions:
    target: str
    source: str = "auto"            # language code or "auto"
    honorifics: str = "localize"    # localize | keep
    profanity: str = "keep"         # keep | soften
    condense: bool = False
    style_note: str = ""


_REFUSAL = re.compile(
    r"(I can(?:no|')t (?:help|assist|translate)|I'm sorry,? but|as an AI|cannot comply|"
    r"saya tidak (?:dapat|bisa) (?:membantu|menerjemahkan)|maaf,? saya tidak)", re.I)
_KANA = re.compile(r"[\u3040-\u30ff]")


class Translator:
    def __init__(self, model: MtModel) -> None:
        self.model = model
        self.server = LlamaServer(model.path, parallel=model.parallel, ctx_per_slot=model.ctx_per_slot)

    def load(self) -> None:
        self.server.start()

    def unload(self) -> None:
        self.server.stop()

    # ------------------------------------------------------------ public

    def translate(self, lines: list[Line], opts: TranslateOptions, done: list[str | None],
                  on_batch: Callable[[list[str | None]], None] | None = None) -> list[str | None]:
        """Fill `done` (same length as lines; None = not translated yet) and return it.
        on_batch is called after every finished batch (for progress and saving)."""
        n = len(lines)
        parts = _split_ranges(n, self.model.parallel, BATCH)
        lock = threading.Lock()

        def run_part(lo: int, hi: int) -> None:
            for b in range(lo, hi, BATCH):
                idx = list(range(b, min(b + BATCH, hi)))
                if all(done[i] is not None for i in idx):
                    continue
                out = self._batch_robust(lines, idx, opts, done)
                with lock:
                    for i, t in zip(idx, out):
                        done[i] = t
                    if on_batch:
                        on_batch(done)

        with ThreadPoolExecutor(max_workers=len(parts)) as ex:
            for f in [ex.submit(run_part, lo, hi) for lo, hi in parts]:
                f.result()
        return done

    # ------------------------------------------------------------ batches

    def _batch_robust(self, lines: list[Line], idx: list[int], opts: TranslateOptions,
                      done: list[str | None]) -> list[str]:
        last_error = ""
        for attempt in range(3):
            try:
                out = self._batch(lines, idx, opts, done, attempt)
            except ValueError as e:  # malformed JSON despite the grammar (e.g. cut off)
                last_error = str(e)
                continue
            problem = self._check(lines, idx, out, opts)
            if not problem:
                return out
            last_error = problem
            log.info("batch %d-%d attempt %d: %s", idx[0], idx[-1], attempt + 1, problem)
        if len(idx) > 1:
            mid = len(idx) // 2
            first = self._batch_robust(lines, idx[:mid], opts, done)
            return first + self._batch_robust(lines, idx[mid:], opts, done)
        log.warning("line %d left untranslated: %s", idx[0], last_error)
        return [""]

    def _check(self, lines: list[Line], idx: list[int], out: list[str], opts: TranslateOptions) -> str:
        for i, t in zip(idx, out):
            src = lines[i].src.strip()
            if src and not t.strip():
                return f"empty translation for line {i + 1}"
            if _REFUSAL.search(t) and not _REFUSAL.search(src):
                return f"refusal in line {i + 1}"
            if opts.target not in ("ja", "zh") and _KANA.search(t) and len(_KANA.findall(t)) > 2:
                return f"line {i + 1} not translated"
        return ""

    def _batch(self, lines: list[Line], idx: list[int], opts: TranslateOptions,
               done: list[str | None], attempt: int) -> list[str]:
        keys = [str(k + 1) for k in range(len(idx))]
        source = {k: lines[i].src for k, i in zip(keys, idx)}
        before = [(lines[j].src, done[j]) for j in range(max(0, idx[0] - CONTEXT_BEFORE), idx[0])]
        after = [lines[j].src for j in range(idx[-1] + 1, min(len(lines), idx[-1] + 1 + CONTEXT_AFTER))]
        limits = {}
        if opts.condense:
            cps = CPS.get(opts.target, 17)
            limits = {k: max(12, int((lines[i].end - lines[i].start) * cps)) for k, i in zip(keys, idx)}
        messages = (_chat_prompt if self.model.prompt == "chat" else _hymt_prompt)(
            source, before, after, limits, opts)
        schema = {
            "type": "object",
            "properties": {k: {"type": "string"} for k in keys},
            "required": keys,
            "additionalProperties": False,
        }
        sampling = dict(self.model.sampling)
        if attempt:
            sampling["temperature"] = min(1.0, sampling.get("temperature", 0.3) + 0.3 * attempt)
        text = self.server.chat(messages, schema=schema, sampling=sampling,
                                max_tokens=200 + 120 * len(idx))
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(f"invalid JSON from model: {e}") from e
        return [str(data.get(k, "")).strip() for k in keys]


def _split_ranges(n: int, parts: int, batch: int) -> list[tuple[int, int]]:
    """Cut 0..n into at most `parts` contiguous ranges, each a multiple of `batch` (but the last)."""
    batches = max(1, -(-n // batch))
    parts = max(1, min(parts, batches))
    per = -(-batches // parts)
    out = []
    for p in range(parts):
        lo, hi = p * per * batch, min(n, (p + 1) * per * batch)
        if lo < hi:
            out.append((lo, hi))
    return out


# ---------------------------------------------------------------- prompts

def _rules(opts: TranslateOptions) -> list[str]:
    tgt = language_name(opts.target)
    rules = [
        "Translate every numbered line into the value with the same number. Never merge, split, skip or "
        "reorder lines. A sentence may continue over several lines: translate each piece so the lines "
        "read naturally in order.",
        f"Write natural, spoken {tgt} the way people really talk in films, not word-for-word and not stiff "
        "textbook language. Keep it concise and quick to read.",
        "Keep each speaker's tone and register: casual stays casual, polite stays polite, rude stays rude.",
        "Keep names as they are. Keep a leading '- ' (two speakers in one subtitle) and keep line breaks "
        "between speakers.",
    ]
    if opts.honorifics == "localize":
        if opts.target == "id":
            rules.append("Japanese honorifics: render them the way Indonesians would address the person. "
                         "-san/-sama/-sensei for adults become 'Pak'/'Bu' + name (or just the name or a "
                         "title such as 'Dok', 'Guru' when that fits better); -kun/-chan become just the "
                         "name; senpai becomes 'Kak' or the name. Do not keep Japanese suffixes.")
        else:
            rules.append("Japanese honorifics (-san, -kun, -chan, -sama, senpai): drop them or use a "
                         f"natural {tgt} equivalent (Mr./Ms., a title, or just the name).")
    else:
        rules.append("Keep Japanese honorifics as they are, fansub style: Tanaka-san, Yuki-chan, senpai, "
                     "sensei.")
    if opts.profanity == "keep":
        swear = " (for example: bangsat, anjing, brengsek, sialan, bajingan; gue/lo in rough speech)" \
            if opts.target == "id" else ""
        rules.append("This is fiction for adults. Keep rude, vulgar and profane speech just as rude in "
                     f"{tgt}, using natural {tgt} swear words and slang{swear}. Never soften, censor, "
                     "or skip a line.")
    else:
        rules.append("Tone down strong profanity to mild words, but keep the meaning and the emotion.")
    if opts.target == "id":
        rules.append("Indonesian register: 'aku/kamu' by default; 'gue/lo' for casual or rough speech "
                     "between friends, rivals or thugs; 'saya/Anda' only for formal speech. Casual "
                     "speech may use everyday words (nggak, udah, gimana, kenapa sih).")
    if opts.condense:
        rules.append("Each line has a length limit in characters (see Limits). If a translation would be "
                     "longer, shorten it while keeping the meaning.")
    if opts.style_note.strip():
        rules.append("Extra instructions from the user: " + opts.style_note.strip())
    return rules


def _context_block(before, after) -> str:
    parts = []
    if before:
        rows = [f"- {s!r} → {t!r}" if t else f"- {s!r}" for s, t in before]
        parts.append("Earlier lines (already translated, do not output them):\n" + "\n".join(rows))
    if after:
        parts.append("Following lines (context only, do not output them):\n"
                     + "\n".join(f"- {s!r}" for s in after))
    return "\n\n".join(parts)


def _chat_prompt(source, before, after, limits, opts) -> list[dict]:
    src = language_name(opts.source) if opts.source not in ("auto", "und", "") else "the source language"
    tgt = language_name(opts.target)
    system = (f"You are a professional subtitle translator for films and series. Translate subtitle lines "
              f"from {src} into {tgt}.\n\nRules:\n" + "\n".join(f"{k}. {r}" for k, r in enumerate(_rules(opts), 1))
              + "\n\nAnswer with the JSON object of translations only.")
    user = []
    ctx = _context_block(before, after)
    if ctx:
        user.append(ctx)
    user.append("Lines to translate:\n" + json.dumps(source, ensure_ascii=False, indent=0))
    if limits:
        user.append("Limits (max characters per line):\n" + json.dumps(limits))
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(user)}]


def _hymt_prompt(source, before, after, limits, opts) -> list[dict]:
    """Hy-MT models have no system prompt; use their 'background + tasks + source' instruction style."""
    tgt = language_name(opts.target)
    background = ["Subtitles of a film or series, translated line by line."]
    ctx = _context_block(before, after)
    if ctx:
        background.append(ctx)
    if limits:
        background.append("Limits (max characters per line): " + json.dumps(limits))
    tasks = _rules(opts) + [f"Translate the values of the JSON object in [Source Text] into {tgt}; keep the "
                            "keys and the JSON structure exactly."]
    content = ("[Background Information]\n" + "\n\n".join(background)
               + "\n\n[Translation Tasks]\n" + "\n".join(f"{k}. {t}" for k, t in enumerate(tasks, 1))
               + "\n\n[Source Text]\n" + json.dumps(source, ensure_ascii=False, indent=0))
    return [{"role": "user", "content": content}]
