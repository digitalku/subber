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
            "--jinja", "--no-webui",
        ]
        env = os.environ | {"LD_LIBRARY_PATH": f"{binary.parent}:{os.environ.get('LD_LIBRARY_PATH', '')}"}
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        logf = open(self.log_path, "w", encoding="utf-8")
        log.info("Starting %s", " ".join(cmd))
        self.proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT, env=env,
                                     cwd=binary.parent, start_new_session=True)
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
        text = self.log_path.read_text(encoding="utf-8", errors="replace")
        if "CUDA" not in text or "offloaded 0/" in text:
            self.stop()
            raise LlamaError("llama-server is not using the GPU (CUDA). Refusing to run on the CPU.\n"
                             + self.log_tail())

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
        return data["choices"][0]["message"].get("content") or ""
