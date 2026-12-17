"""Whisper-family models (kotoba-whisper, whisper-large-v3, anime-whisper) via transformers, on the GPU.

Input: 16 kHz mono audio plus speech chunks of at most ~28 s (from VAD). Each chunk is
decoded with Whisper timestamp tokens, so one chunk can yield several timed segments.
"""

from __future__ import annotations

import re

import numpy as np
import torch

from ..gpu import require_cuda

SR = 16000
_TS = re.compile(r"<\|(\d+\.\d+)\|>")


class WhisperEngine:
    def __init__(self, model, batch_size: int = 16):
        self.model_info = model
        self.batch_size = batch_size
        self.processor = None
        self.model = None

    def load(self) -> None:
        from transformers import WhisperForConditionalGeneration, WhisperProcessor
        dev = require_cuda()
        path = str(self.model_info.path)
        self.processor = WhisperProcessor.from_pretrained(path)
        self.model = WhisperForConditionalGeneration.from_pretrained(path, dtype=torch.float16).to(dev).eval()

    def unload(self) -> None:
        self.model = None
        self.processor = None
        torch.cuda.empty_cache()

    @torch.inference_mode()
    def transcribe(self, wav: np.ndarray, chunks: list[tuple[float, float]], language: str = "ja",
                   progress=None) -> list[dict]:
        """Return (segments, language). language="auto" detects it once from the first chunks."""
        tok = self.processor.tokenizer
        if language == "auto":
            language = self.detect_language(wav, chunks)
        segments: list[dict] = []
        for b in range(0, len(chunks), self.batch_size):
            batch = chunks[b: b + self.batch_size]
            feats = self._features(wav, batch)
            ids = self.model.generate(
                feats, language=language, task="transcribe", return_timestamps=True,
                no_repeat_ngram_size=0, num_beams=1,
            )
            texts = tok.batch_decode(ids, skip_special_tokens=False, decode_with_timestamps=True)
            for (cs, ce), text in zip(batch, texts):
                segments.extend(_parse(text, cs, ce))
            if progress:
                progress(min(1.0, (b + len(batch)) / len(chunks)))
        return segments, language

    def _features(self, wav: np.ndarray, batch: list[tuple[float, float]]) -> torch.Tensor:
        audios = [wav[int(s * SR): int(e * SR)] for s, e in batch]
        return self.processor.feature_extractor(
            audios, sampling_rate=SR, return_tensors="pt", device="cuda",
        ).input_features.to(require_cuda(), torch.float16)

    @torch.inference_mode()
    def detect_language(self, wav: np.ndarray, chunks: list[tuple[float, float]], sample: int = 8) -> str:
        """Majority vote of Whisper's language guess over the longest few speech chunks."""
        if not chunks:
            return "en"
        picked = sorted(chunks, key=lambda c: c[1] - c[0], reverse=True)[:sample]
        lang_ids = self.model.detect_language(self._features(wav, picked))
        codes = [t.strip("<|>") for t in self.processor.tokenizer.convert_ids_to_tokens(lang_ids.flatten().tolist())]
        return max(set(codes), key=codes.count)


def _parse(text: str, chunk_start: float, chunk_end: float) -> list[dict]:
    """'<|0.00|>text<|2.40|><|2.40|>more<|5.00|>' -> timed segments (absolute seconds)."""
    text = re.sub(r"<\|(?!\d)[^|]*\|>", "", text)  # drop non-timestamp special tokens
    out: list[dict] = []
    pos, last_t = 0, 0.0
    pending_start = None
    for m in _TS.finditer(text):
        t = float(m.group(1))
        piece = text[pos: m.start()].strip()
        if piece:
            start = pending_start if pending_start is not None else last_t
            out.append({"start": chunk_start + start, "end": chunk_start + t, "text": piece})
            pending_start = None
        else:
            pending_start = t
        last_t, pos = t, m.end()
    tail = text[pos:].strip()
    if tail:  # no closing timestamp: runs to the end of the chunk
        start = pending_start if pending_start is not None else last_t
        out.append({"start": chunk_start + start, "end": chunk_end, "text": tail})
    for s in out:
        s["start"] = round(min(max(s["start"], chunk_start), chunk_end), 3)
        s["end"] = round(min(max(s["end"], s["start"]), chunk_end), 3)
    return out
