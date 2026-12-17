"""Run llama.cpp's llama-server (prebuilt CUDA build in bin/llama/) as a child process.

The server lives only while translations run: start() loads the GGUF onto the GPU,
stop() ends the process and frees all VRAM.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from ..config import DATA_DIR, ROOT

log = logging.getLogger("subber.llama")

LLAMA_DIR = ROOT / "bin" / "llama"


class LlamaError(RuntimeError):
    pass


def server_binary() -> Path:
    for p in sorted(LLAMA_DIR.glob("**/llama-server")):
        if os.access(p, os.X_OK):
            return p
    raise LlamaError("llama-server not found in bin/llama/. Run ./update.sh to install llama.cpp.")


def gpu_memory_of(pid: int) -> float:
    """VRAM (MiB) used by a process, from nvidia-smi; 0 if it has none."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return 0.0
    total = 0.0
    for row in out.splitlines():
        parts = [x.strip() for x in row.split(",")]
        if len(parts) == 2 and parts[0] == str(pid) and parts[1].replace(".", "").isdigit():
            total += float(parts[1])
    return total


def _die_with_parent() -> None:
    """Runs in the child before exec: ask Linux to SIGTERM llama-server if Subber dies,
    so a crash or kill never leaves the model sitting in VRAM."""
    import ctypes
    import signal
    PR_SET_PDEATHSIG = 1
    ctypes.CDLL("libc.so.6", use_errno=True).prctl(PR_SET_PDEATHSIG, signal.SIGTERM)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class LlamaServer:
    def __init__(self, model_path: Path, *, ctx_per_slot: int = 8192, parallel: int = 4) -> None:
        self.model_path = model_path
        self.ctx_per_slot = ctx_per_slot
        self.parallel = parallel
        self.proc: subprocess.Popen | None = None
        self.port = 0
        self.log_path = DATA_DIR / "llama-server.log"

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, timeout: float = 600) -> None:
        if self.running:
            return
        binary = server_binary()
        self.port = _free_port()
        cmd = [
            str(binary), "-m", str(self.model_path),
            "--host", "127.0.0.1", "--port", str(self.port),
            "-ngl", "999",                      # every layer on the GPU (never the CPU)
            "-c", str(self.ctx_per_slot * self.parallel), "-np", str(self.parallel),
            "--jinja",
        ]
        env = os.environ | {"LD_LIBRARY_PATH": f"{binary.parent}:{os.environ.get('LD_LIBRARY_PATH', '')}"}
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        logf = open(self.log_path, "w", encoding="utf-8")
        log.info("Starting %s", " ".join(cmd))
        self.proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT, env=env,
                                     cwd=binary.parent, start_new_session=True,
                                     preexec_fn=_die_with_parent)
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            if self.proc.poll() is not None:
                raise LlamaError(f"llama-server exited while loading the model:\n{self.log_tail()}")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2) as r:
                    if r.status == 200:
                        self._check_gpu()
                        return
            except (urllib.error.URLError, ConnectionError, TimeoutError):
                pass
            time.sleep(1)
        self.stop()
        raise LlamaError("llama-server did not become ready in time.")

    def _check_gpu(self) -> None:
        """The model must sit in VRAM: the process has to hold at least ~70 % of the GGUF size
        on the GPU (asked from nvidia-smi, which does not depend on llama.cpp's log format)."""
        used_mib = gpu_memory_of(self.proc.pid)
        need_mib = 0.7 * self.model_path.stat().st_size / 2**20
        if used_mib < need_mib:
            self.stop()
            raise LlamaError(f"llama-server holds only {used_mib:.0f} MiB of VRAM for a "
                             f"{need_mib / 0.7:.0f} MiB model, so it is not running on the GPU. "
                             "Refusing to run on the CPU.\n" + self.log_tail())
        log.info("llama-server uses %.0f MiB of VRAM", used_mib)

    def stop(self) -> None:
        if self.proc is None:
            return
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(5)
        self.proc = None

    def log_tail(self, n: int = 15) -> str:
        try:
            return "\n".join(self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
        except OSError:
            return ""

    def chat(self, messages: list[dict], *, schema: dict | None = None, max_tokens: int = 4096,
             sampling: dict | None = None, timeout: float = 600) -> str:
        body = {"messages": messages, "max_tokens": max_tokens, "stream": False,
                "chat_template_kwargs": {"enable_thinking": False}} | (sampling or {})
        if schema is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "out", "schema": schema}}
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/chat/completions",
                                     data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.load(r)
        except urllib.error.HTTPError as e:
            raise LlamaError(f"llama-server error {e.code}: {e.read()[:500]!r}") from e
        usage = data.get("usage") or {}
        log.debug("tokens: prompt %s, completion %s", usage.get("prompt_tokens"), usage.get("completion_tokens"))
        self.max_tokens_seen = max(getattr(self, "max_tokens_seen", 0), usage.get("total_tokens") or 0)
        return data["choices"][0]["message"].get("content") or ""
