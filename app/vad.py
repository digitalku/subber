"""Voice activity detection with Silero VAD on the GPU.

Silero is a small recurrent model that reads 512-sample windows (32 ms at 16 kHz) one
after another. To make that fast on the GPU, the audio is cut into many equal pieces that
are processed side by side as one batch; each piece starts ~1 s early so its state is warm
by the time its own windows begin.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import torch

from .gpu import require_cuda

SR = 16000
WIN = 512                      # samples per VAD window
WIN_SEC = WIN / SR             # 0.032 s


@dataclass
class VadParams:
    threshold: float = 0.5         # speech starts above this probability
    neg_threshold: float = 0.35    # and ends below this one
    min_speech: float = 0.25       # seconds; shorter blips are dropped
    min_silence: float = 0.30      # seconds; shorter pauses don't split speech
    pad: float = 0.20              # seconds added before/after each region


_model = None


def _load():
    global _model
    if _model is None:
        from silero_vad import load_silero_vad
        _model = load_silero_vad().to(require_cuda()).eval()
    return _model


def unload() -> None:
    global _model
    _model = None
    torch.cuda.empty_cache()


@torch.inference_mode()
def speech_probs(wav: np.ndarray, streams: int = 64, warmup: int = 31, progress=None) -> np.ndarray:
    """Speech probability per 32 ms window for 16 kHz mono float32 audio."""
    model = _load()
    dev = require_cuda()
    n_win = max(1, math.ceil(len(wav) / WIN))
    audio = torch.zeros(n_win * WIN, dtype=torch.float32, device=dev)
    audio[: len(wav)] = torch.from_numpy(np.ascontiguousarray(wav, dtype=np.float32)).to(dev)
    frames = audio.view(n_win, WIN)

    streams = max(1, min(streams, n_win))
    per = math.ceil(n_win / streams)
    length = per + warmup
    # (streams, length, WIN): stream s covers windows [s*per - warmup, (s+1)*per)
    padded = torch.cat([torch.zeros(warmup, WIN, device=dev), frames,
                        torch.zeros(streams * per - n_win, WIN, device=dev)])
    idx = (torch.arange(streams, device=dev)[:, None] * per) + torch.arange(length, device=dev)[None, :]
    batch = padded[idx]

    model.reset_states()
    out = torch.empty(streams, length, device=dev)
    step_report = max(1, length // 50)
    for t in range(length):
        out[:, t] = model(batch[:, t], SR).squeeze(-1)
        if progress and t % step_report == 0:
            progress(t / length)
    probs = out[:, warmup:].reshape(-1)[:n_win]
    return probs.float().cpu().numpy()


def regions_from_probs(probs: np.ndarray, duration: float, p: VadParams = VadParams()) -> list[tuple[float, float]]:
    """Turn window probabilities into (start, end) speech regions in seconds."""
    regions: list[list[float]] = []
    in_speech = False
    start = 0
    for i, pr in enumerate(probs):
        if not in_speech and pr >= p.threshold:
            in_speech, start = True, i
        elif in_speech and pr < p.neg_threshold:
            in_speech = False
            regions.append([start * WIN_SEC, i * WIN_SEC])
    if in_speech:
        regions.append([start * WIN_SEC, len(probs) * WIN_SEC])

    merged: list[list[float]] = []
    for r in regions:  # close short pauses
        if merged and r[0] - merged[-1][1] < p.min_silence:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    out = []
    for s, e in merged:
        if e - s < p.min_speech:
            continue
        out.append((max(0.0, s - p.pad), min(duration, e + p.pad)))
    final: list[tuple[float, float]] = []
    for s, e in out:  # padding may make neighbours overlap
        if final and s <= final[-1][1]:
            final[-1] = (final[-1][0], max(e, final[-1][1]))
        else:
            final.append((s, e))
    return final


def chunk_regions(regions: list[tuple[float, float]], probs: np.ndarray,
                  max_len: float = 28.0, min_cut: float = 16.0) -> list[tuple[float, float]]:
    """Group speech regions into chunks of at most max_len seconds for the ASR model.

    A region longer than max_len is cut at the least speech-like window between
    min_cut and max_len seconds into it, so cuts land in pauses where possible.
    """
    pieces: list[tuple[float, float]] = []
    for s, e in regions:
        while e - s > max_len:
            a, b = int((s + min_cut) / WIN_SEC), int((s + max_len) / WIN_SEC)
            cut = (a + int(np.argmin(probs[a:b]))) * WIN_SEC if b > a else s + max_len
            pieces.append((s, cut))
            s = cut
        pieces.append((s, e))

    chunks: list[list[float]] = []
    for s, e in pieces:
        if chunks and e - chunks[-1][0] <= max_len and s - chunks[-1][1] < 2.0:
            chunks[-1][1] = e
        else:
            chunks.append([s, e])
    return [(s, e) for s, e in chunks]
