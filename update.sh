#!/usr/bin/env bash
# Install/update Subber's Python dependencies. --torch also upgrades PyTorch.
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
echo "Done."
