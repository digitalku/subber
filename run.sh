#!/usr/bin/env bash
# Start Subber. Extra arguments are passed on, e.g. ./run.sh --port 8199
# GPU only: never falls back to the CPU.
source "$(dirname "$(readlink -f "$0")")/env.sh"

for a in "$@"; do
  [ "$a" = "--cpu" ] && { echo "!! --cpu is not allowed. Subber only runs on the GPU."; exit 1; }
done

if ! nvidia-smi -L >/dev/null 2>&1; then
  echo "!! NVIDIA driver is not working (nvidia-smi failed)."
  echo "   After a driver update, reboot so the kernel module matches the driver."
  exit 1
fi
if ! python -c "import torch,sys; sys.exit(0 if torch.cuda.is_available() else 1)"; then
  echo "!! PyTorch cannot access CUDA. Not starting (Subber never runs on the CPU)."
  exit 1
fi
for tool in ffmpeg ffprobe; do
  command -v "$tool" >/dev/null 2>&1 || { echo "!! $tool not found. Install it: sudo apt install ffmpeg"; exit 1; }
done

cd "$ROOT"
exec python -m app "$@"
