"""Translation models (local LLMs in GGUF format, run by llama.cpp's llama-server on the GPU).

Each model declares its target languages, so the UI offers only what the model supports.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..asr import whisper_languages
from ..config import MODELS_DIR

MULTILINGUAL = "*"

# Hy-MT3 language list (model card, "Supported Languages"); the main film languages are enough here.
HY_MT3_LANGUAGES = (
    "id", "en", "ja", "zh", "ko", "th", "vi", "ms", "tl", "fr", "de", "es", "pt", "it", "ru", "ar", "hi",
    "tr", "nl", "pl", "uk", "cs", "sv", "fi", "da", "no", "el", "he", "hu", "ro", "fa", "ur", "bn", "km", "my",
)


@dataclass(frozen=True)
class MtModel:
    id: str
    label: str
    repo: str                       # Hugging Face repo of the GGUF file
    file: str                       # GGUF file name
    folder: str                     # under models/mt/
    languages: tuple[str, ...]      # target languages, or (MULTILINGUAL,)
    vram_gb: float
    prompt: str = "chat"            # "chat" (system + instructions) or "hymt" (Hy-MT instruction format)
    sampling: dict = field(default_factory=dict)
    parallel: int = 4               # llama-server slots (contiguous parts of a file translated at once)
    ctx_per_slot: int = 8192        # tokens per slot; weights + KV cache must fit in 24 GB
    note: str = ""

    @property
    def path(self) -> Path:
        return MODELS_DIR / "mt" / self.folder / self.file

    @property
    def installed(self) -> bool:
        return self.path.is_file()

    def target_options(self, source: str | None = None) -> list[dict]:
        names = whisper_languages() | {"id": "Indonesian", "en": "English", "tl": "Filipino"}
        if MULTILINGUAL in self.languages:
            codes = sorted(names, key=lambda c: names[c])
        else:
            codes = sorted(self.languages, key=lambda c: names.get(c, c))
        return [{"id": c, "label": names.get(c, c)} for c in codes if c != source]

    def to_dict(self) -> dict:
        return {"id": self.id, "label": self.label, "installed": self.installed, "repo": self.repo,
                "vram_gb": self.vram_gb, "languages": self.target_options(), "note": self.note}


MODELS = [
    MtModel("gemma-4-31b", "Gemma 4 31B (QAT Q4)", "google/gemma-4-31B-it-qat-q4_0-gguf",
            "gemma-4-31B_q4_0-it.gguf", "gemma-4-31b-qat", (MULTILINGUAL,), 21,
            sampling={"temperature": 0.3, "top_p": 0.95, "top_k": 64}, ctx_per_slot=4096,
            note="General model, follows style instructions well. Slowest of the three."),
    MtModel("hy-mt3-30b-a3b", "Hy-MT3 30B-A3B (Q4)", "tencent/Hy-MT3-30B-A3B-GGUF",
            "Hy-MT3-30B-A3B-Q4_K_M.gguf", "hy-mt3-30b-a3b", HY_MT3_LANGUAGES, 21, prompt="hymt",
            sampling={"temperature": 0.7, "top_p": 1.0, "top_k": -1, "repeat_penalty": 1.0},
            note="Dedicated translation model (Tencent); only 3B active, fast."),
    MtModel("hy-mt3-7b", "Hy-MT3 7B (Q4)", "tencent/Hy-MT3-7B-GGUF",
            "Hy-MT3-7B-Q4_K_M.gguf", "hy-mt3-7b", HY_MT3_LANGUAGES, 7, prompt="hymt",
            sampling={"temperature": 0.7, "top_p": 0.6, "top_k": 20, "repeat_penalty": 1.05},
            note="Small dedicated translation model; fastest, least nuance."),
]


def get_model(model_id: str) -> MtModel:
    for m in MODELS:
        if m.id == model_id:
            return m
    raise KeyError(f"Unknown translation model: {model_id}")


def language_name(code: str) -> str:
    return (whisper_languages() | {"id": "Indonesian", "en": "English", "tl": "Filipino"}).get(code, code)
