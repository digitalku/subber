"""GPU checks. Subber never runs AI work on the CPU."""

from __future__ import annotations

import torch


class GPUUnavailable(RuntimeError):
    pass


def require_cuda() -> torch.device:
    """Return the CUDA device or raise. Never falls back to the CPU."""
    if not torch.cuda.is_available():
        raise GPUUnavailable("CUDA is not available; Subber does not run on the CPU.")
    return torch.device("cuda", 0)


def gpu_status() -> dict:
    """Name and VRAM of GPU 0, as seen by the whole system (other apps included)."""
    if not torch.cuda.is_available():
        return {"available": False}
    free, total = torch.cuda.mem_get_info(0)
    return {
        "available": True,
        "name": torch.cuda.get_device_name(0),
        "vram_total_gb": round(total / 1024**3, 1),
        "vram_used_gb": round((total - free) / 1024**3, 1),
        "vram_free_gb": round(free / 1024**3, 1),
        "torch": torch.__version__,
        "cuda": torch.version.cuda,
    }
