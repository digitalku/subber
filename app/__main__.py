"""Entry point: python -m app [--host HOST] [--port PORT]"""

from __future__ import annotations

import argparse

import uvicorn

from .config import DEFAULT_HOST, DEFAULT_PORT


def main() -> None:
    parser = argparse.ArgumentParser(prog="subber")
    parser.add_argument("--host", default=DEFAULT_HOST, help="listen address (default: all interfaces)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args()
    # timeout_graceful_shutdown: open WebSockets must not keep the server alive on Ctrl+C / SIGTERM
    uvicorn.run("app.main:create_app", factory=True, host=args.host, port=args.port,
                timeout_graceful_shutdown=3)


if __name__ == "__main__":
    main()
