"""Entry point: python -m services.asr.main (from gpu_workers directory)."""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

import uvicorn

from .app import create_app
from .config import load_settings


def main() -> int:
    parser = argparse.ArgumentParser(description="Muse-v0.1 M1 consent ASR service (CPU).")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--model-dir", type=Path, default=None)
    parser.add_argument("--model-name", default=None)
    parser.add_argument("--device", default=None)
    parser.add_argument("--compute-type", default=None)
    parser.add_argument("--cpu-threads", type=int, default=None)
    args = parser.parse_args()

    settings = load_settings()
    if args.host:
        settings.host = args.host
    if args.port:
        settings.port = args.port
    if args.model_dir:
        settings.model_dir = args.model_dir
    if args.model_name:
        settings.model_name = args.model_name
    if args.device:
        settings.device = args.device
    if args.compute_type:
        settings.compute_type = args.compute_type
    if args.cpu_threads:
        settings.cpu_threads = args.cpu_threads

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    app = create_app(settings=settings)
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
