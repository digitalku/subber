#!/usr/bin/env bash
# Install/update Subber's Python dependencies and llama.cpp. --torch also upgrades PyTorch.
set -e
source "$(dirname "$(readlink -f "$0")")/env.sh"

if [ ! -x "$VIRTUAL_ENV/bin/python" ]; then
  echo "== Create venv (Python 3.12)"
  uv venv --python 3.12 "$VIRTUAL_ENV"
fi

if [ "$1" = "--torch" ] || ! python -c "import torch" >/dev/null 2>&1; then
  echo "== Install/upgrade PyTorch (cu130)"
  uv pip install -U torch torchaudio --index-url https://download.pytorch.org/whl/cu130
fi

echo "== Install requirements"
uv pip install -r "$ROOT/requirements.txt"
# llama.cpp (translation runtime): prebuilt Ubuntu CUDA build, pinned; change LLAMA_TAG to update.
LLAMA_TAG=b13412
LLAMA_CUDA=13.5
# SHA-256 of the release archives as published by GitHub for this tag (update together with LLAMA_TAG)
LLAMA_SHA256="407701c38b4ab4d2eaed953f91532b4e59f79f9fa53d1f9d0425bb6e15a19fd2"
CUDART_SHA256="eb470e9cb64614d851aae21b8e6b6275dc38127f4a3d006d739eb07b7059612d"
LLAMA_DIR="$ROOT/bin/llama"
if [ ! -x "$LLAMA_DIR/llama-$LLAMA_TAG/llama-server" ]; then
  echo "== Install llama.cpp $LLAMA_TAG (CUDA $LLAMA_CUDA)"
  mkdir -p "$LLAMA_DIR"
  base="https://github.com/ggml-org/llama.cpp/releases/download/$LLAMA_TAG"
  main="llama-$LLAMA_TAG-bin-ubuntu-cuda-$LLAMA_CUDA-x64.tar.gz"
  cudart="cudart-llama-$LLAMA_TAG-bin-ubuntu-cuda-$LLAMA_CUDA-x64.tar.gz"
  for f in "$main" "$cudart"; do
    curl -fL --retry 3 -C - -o "$LLAMA_DIR/$f" "$base/$f"
  done
  (cd "$LLAMA_DIR" && printf '%s  %s\n%s  %s\n' "$LLAMA_SHA256" "$main" "$CUDART_SHA256" "$cudart" | sha256sum -c -) \
    || { echo "Checksum mismatch: not installing llama.cpp"; rm -f "$LLAMA_DIR"/*.tar.gz; exit 1; }
  tar xzf "$LLAMA_DIR/$main" -C "$LLAMA_DIR"
  # CUDA runtime libraries go next to llama-server (it is started with LD_LIBRARY_PATH=its folder)
  tar xzf "$LLAMA_DIR/$cudart" -C "$LLAMA_DIR/llama-$LLAMA_TAG" --strip-components=1
  # keep only the pinned version
  find "$LLAMA_DIR" -maxdepth 1 -mindepth 1 -type d ! -name "llama-$LLAMA_TAG" -exec rm -rf {} +
  rm -f "$LLAMA_DIR"/*.tar.gz
fi

echo "Done."
