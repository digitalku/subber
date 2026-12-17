"""ASR adapters. Each model is an entry in MODELS; the UI lists them via /api/options.

The source languages a job can use follow the chosen model: a Japanese-only model
offers Japanese only, a multilingual Whisper model offers every Whisper language
plus auto-detection.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..config import MODELS_DIR

AUTO = "auto"
MULTILINGUAL = "*"


def whisper_languages() -> dict[str, str]:
    """ISO code -> English name for every language Whisper knows (from transformers)."""
    from transformers.models.whisper.tokenization_whisper import LANGUAGES
    return {code: name.title() for code, name in LANGUAGES.items()}


@dataclass(frozen=True)
class AsrModel:
    id: str
    label: str
    kind: str                            # adapter type
    repo: str                            # Hugging Face repo the weights come from
    folder: str                          # under models/asr/
    languages: tuple[str, ...] = ("ja",)  # or (MULTILINGUAL,)
    note: str = ""

    @property
    def path(self):
        return MODELS_DIR / "asr" / self.folder

    @property
    def installed(self) -> bool:
        return (self.path / "config.json").is_file() and any(self.path.glob("*.safetensors"))

    @property
    def multilingual(self) -> bool:
        return MULTILINGUAL in self.languages

    def language_options(self) -> list[dict]:
        """Source-language choices for the New job dialog."""
        names = whisper_languages()
        if self.multilingual:
            codes = sorted(names, key=lambda c: names[c])
            return [{"id": AUTO, "label": "Auto-detect"}] + [{"id": c, "label": names[c]} for c in codes]
        return [{"id": c, "label": names.get(c, c)} for c in self.languages]

    def supports(self, language: str) -> bool:
        if self.multilingual:
            return language == AUTO or language in whisper_languages()
        return language in self.languages

    def to_dict(self) -> dict:
        return {"id": self.id, "label": self.label, "installed": self.installed, "repo": self.repo,
                "multilingual": self.multilingual, "languages": self.language_options(), "note": self.note}


MODELS = [
    AsrModel("whisper-large-v3", "whisper-large-v3 · multilingual", "whisper",
             "openai/whisper-large-v3", "whisper-large-v3", languages=(MULTILINGUAL,),
             note="Most accurate in our tests (Japanese too). About 100× realtime."),
    AsrModel("kotoba-whisper-v2", "kotoba-whisper v2.0 · Japanese", "whisper",
             "kotoba-tech/kotoba-whisper-v2.0", "kotoba-whisper-v2.0",
             note="Japanese only. About 2× faster, slightly less accurate."),
    AsrModel("anime-whisper", "anime-whisper · Japanese anime / game dialogue", "whisper",
             "litagin/anime-whisper", "anime-whisper",
             note="Japanese only. Tuned for acted anime/game lines; no per-sentence timestamps."),
]


def get_model(model_id: str) -> AsrModel:
    for m in MODELS:
        if m.id == model_id:
            return m
    raise KeyError(f"Unknown ASR model: {model_id}")


def create_engine(model_id: str):
    m = get_model(model_id)
    if not m.installed:
        raise RuntimeError(f"ASR model '{m.label}' is not installed (expected in {m.path})")
    if m.kind == "whisper":
        from .whisper_hf import WhisperEngine
        return WhisperEngine(m)
    raise RuntimeError(f"No adapter for model kind '{m.kind}'")
