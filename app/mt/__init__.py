"""Translation models (local LLMs). Engines arrive in a later step; this registry already
drives the New job dialog, so the target languages offered follow the chosen model.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..asr import whisper_languages

MULTILINGUAL = "*"


@dataclass(frozen=True)
class MtModel:
    id: str
    label: str
    repo: str                       # Hugging Face repo; empty until verified with the adapter
    languages: tuple[str, ...]      # target languages, or (MULTILINGUAL,)
    vram_gb: float
    note: str = ""

    @property
    def installed(self) -> bool:
        return False  # no translation engine yet

    def target_options(self, source: str | None = None) -> list[dict]:
        names = whisper_languages() | {"id": "Indonesian", "en": "English"}
        if MULTILINGUAL in self.languages:
            codes = sorted(names, key=lambda c: names[c])
        else:
            codes = list(self.languages)
        return [{"id": c, "label": names.get(c, c)} for c in codes if c != source]

    def to_dict(self) -> dict:
        return {"id": self.id, "label": self.label, "installed": self.installed, "repo": self.repo,
                "vram_gb": self.vram_gb, "languages": self.target_options(), "note": self.note}


# Language lists to verify against each model card when its adapter is added.
MODELS = [
    MtModel("gemma-4-31b", "Gemma 4 31B (Q4)", "google/gemma-4-31B-it", (MULTILINGUAL,), 19,
            note="Google lists 140+ languages; quality varies by language."),
    MtModel("gemma-4-26b-moe", "Gemma 4 26B MoE (Q4)", "", (MULTILINGUAL,), 16),
    MtModel("hy-mt2-30b-a3b", "Hy-MT2 30B-A3B", "", ("id", "en", "ja", "zh", "ko"), 18,
            note="Dedicated translation model; language list to be checked against its model card."),
]


def get_model(model_id: str) -> MtModel:
    for m in MODELS:
        if m.id == model_id:
            return m
    raise KeyError(f"Unknown translation model: {model_id}")
