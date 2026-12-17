"""Blind comparison of translation models on a subtitle file.

Translates the file with every installed model (or --models), then writes a side-by-side
HTML page with the models hidden behind shuffled letters (A, B, C...). The answer key is
written to a separate file so the reader can judge first and look later.

Usage:
  python tools/mt_compare.py tests/fixtures/dialogue-ja.srt --target id --out <dir>
"""

from __future__ import annotations

import argparse
import html
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import mt, subformats  # noqa: E402
from app.mt.translate import TranslateOptions, Translator  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("subtitles", type=Path)
    ap.add_argument("--target", default="id")
    ap.add_argument("--models", nargs="*", default=None)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--honorifics", default="localize")
    ap.add_argument("--profanity", default="keep")
    ap.add_argument("--seed", type=int, default=None)
    args = ap.parse_args()

    lines, _ = subformats.parse(args.subtitles.read_bytes(), args.subtitles.name)
    source = subformats.guess_language(lines)
    models = [mt.get_model(m) for m in args.models] if args.models else [m for m in mt.MODELS if m.installed]
    if not models:
        print("No translation model installed.")
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    opts = TranslateOptions(target=args.target, source=source, honorifics=args.honorifics,
                            profanity=args.profanity)
    results = {}
    for m in models:
        cache = args.out / f"{m.id}.{args.target}.json"
        if cache.is_file():
            results[m.id] = json.loads(cache.read_text(encoding="utf-8"))
            print(f"{m.id}: cached")
            continue
        t = Translator(m)
        t0 = time.monotonic()
        t.load()
        load_s = time.monotonic() - t0
        t0 = time.monotonic()
        try:
            out = t.translate(lines, opts, [None] * len(lines))
        finally:
            t.unload()
        secs = time.monotonic() - t0
        results[m.id] = {"lines": out, "load_seconds": round(load_s, 1), "seconds": round(secs, 1)}
        cache.write_text(json.dumps(results[m.id], ensure_ascii=False), encoding="utf-8")
        print(f"{m.id}: load {load_s:.0f} s, translate {secs:.1f} s ({len(lines) / secs:.1f} lines/s), "
              f"largest request {getattr(t.server, 'max_tokens_seen', 0)} of {m.ctx_per_slot} tokens per slot")

    ids = list(results)
    random.Random(args.seed).shuffle(ids)
    letters = {mid: chr(ord("A") + i) for i, mid in enumerate(ids)}
    key = {letters[mid]: {"model": mid, "load_seconds": results[mid]["load_seconds"],
                          "seconds": results[mid]["seconds"]} for mid in ids}
    (args.out / "answer-key.json").write_text(json.dumps(key, indent=2), encoding="utf-8")

    head = "".join(f"<th>{letters[mid]}</th>" for mid in ids)
    rows = []
    for i, ln in enumerate(lines):
        cells = "".join(f"<td>{html.escape(results[mid]['lines'][i] or '—')}</td>" for mid in ids)
        rows.append(f"<tr><td class=n>{i + 1}</td><td class=src>{html.escape(ln.src)}</td>{cells}</tr>")
    page = f"""<!DOCTYPE html><html lang="en"><meta charset="utf-8">
<title>Blind translation comparison</title>
<style>
body{{font:15px/1.5 system-ui,sans-serif;margin:24px;background:#111;color:#eee}}
table{{border-collapse:collapse;width:100%}} th,td{{border:1px solid #333;padding:6px 10px;vertical-align:top;white-space:pre-line}}
th{{background:#1d1d1d;position:sticky;top:0}} td.n{{color:#777;width:2em}} td.src{{color:#ffe9a8;width:22%}}
</style>
<h1>Blind comparison: {html.escape(args.subtitles.name)} → {args.target}</h1>
<p>Models are hidden behind letters. Pick the best column overall (natural, faithful, tone, honorifics, rough
lines), then look at answer-key.json.</p>
<table><tr><th>#</th><th>Source</th>{head}</tr>{''.join(rows)}</table></html>"""
    (args.out / "compare.html").write_text(page, encoding="utf-8")
    print("wrote", args.out / "compare.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
