"""Entry point: python -m services.session_bridge.main (run inside flashhead conda env on node-3)."""
from __future__ import annotations

import argparse
import logging

import uvicorn

from .app import create_app
from .config import BridgeSettings


def main() -> int:
    parser = argparse.ArgumentParser(description="Muse-v0.1 M2 session bridge (FlashHead Lite + omni orchestration).")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()
    settings = BridgeSettings.from_env()
    if args.host:
        settings.host = args.host
    if args.port:
        settings.port = args.port
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    app = create_app(settings=settings)
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
