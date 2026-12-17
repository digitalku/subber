# Subber

Subber is a local web app that makes subtitles from films and audio, mainly Japanese. It can then translate them, for example into Indonesian or English. Everything runs on your own NVIDIA GPU. Nothing is sent to a cloud service.

- **Transcribe**: upload a video or audio file. Subber extracts the dialogue track and, for 5.1/7.1, uses the center channel. It finds the speech with Silero VAD, transcribes it with Whisper, and splits it into subtitle lines that follow common reading-speed rules.
- **Import**: you can also start from an existing SRT, VTT or ASS file.
- **Translate**: translate one or many finished projects in one go with a local LLM via llama.cpp. Gemma 4 31B is the default. Honorifics can be localized or kept, profanity kept or softened, and long lines can be condensed if you want.
- **Download**: SRT or VTT, as the original, the translation, or bilingual.

## Requirements

- Linux with an NVIDIA GPU. 24 GB VRAM is recommended for the default translation model; ASR alone needs much less. Subber refuses to run on the CPU.
- A working NVIDIA driver (`nvidia-smi`) and `ffmpeg`/`ffprobe` on the PATH.
- `curl`.

Python, the virtualenv and llama.cpp are installed inside the Subber folder. System Python is not used.

## Install

```bash
git clone git@github.com:digitalku/subber.git
cd subber

# 1. Portable uv in ./bin
curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$PWD/bin" UV_NO_MODIFY_PATH=1 sh

# 2. Python 3.12 venv, PyTorch (CUDA 13.0), requirements, llama.cpp
./update.sh
```

## Models

Download the models you want into `models/`. Models that are missing show up as "(not installed)" in the UI.

```bash
source env.sh

# Speech recognition (default: whisper-large-v3)
hf download openai/whisper-large-v3          --local-dir models/asr/whisper-large-v3
hf download kotoba-tech/kotoba-whisper-v2.0  --local-dir models/asr/kotoba-whisper-v2.0   # optional
hf download litagin/anime-whisper            --local-dir models/asr/anime-whisper         # optional

# Translation (default: Gemma 4 31B QAT, ~18 GB; if Hugging Face asks you to accept a license, do that and run `hf auth login` first)
hf download google/gemma-4-31B-it-qat-q4_0-gguf gemma-4-31B_q4_0-it.gguf --local-dir models/mt/gemma-4-31b-qat
hf download tencent/Hy-MT3-30B-A3B-GGUF Hy-MT3-30B-A3B-Q4_K_M.gguf     --local-dir models/mt/hy-mt3-30b-a3b   # optional, faster
hf download tencent/Hy-MT3-7B-GGUF Hy-MT3-7B-Q4_K_M.gguf               --local-dir models/mt/hy-mt3-7b        # optional, small
```

## Run

```bash
./run.sh                 # http://localhost:8190, also reachable from the LAN
./run.sh --port 8199     # other port
```

Projects, uploads and results are stored in `data/`.

There is no password yet, so only run Subber on a network you trust.

**Shared GPU:** while translating, the default model uses about 22 GB of VRAM. Don't run other GPU-heavy apps at the same time. The model is unloaded when the queue is empty.

## Update

```bash
git pull && ./update.sh            # ./update.sh --torch also upgrades PyTorch
```

## Development

```bash
source env.sh && python -m pytest -q
```

- Design notes and the TODO list: [docs/design.md](docs/design.md)
- Audio rules: [docs/audio-format.md](docs/audio-format.md)
- Converter contract: [docs/subberconverter-spec.md](docs/subberconverter-spec.md)
