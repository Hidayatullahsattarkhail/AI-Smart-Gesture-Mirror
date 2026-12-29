"""Command line entry point: ``python -m mirror``."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import sys

from mirror import __version__
from mirror.core.config import load_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mirror", description="Smart Mirror engine")
    parser.add_argument("--config", help="path to config.json (default: ./config.json)")
    parser.add_argument("--host", help="bind address (default from config)")
    parser.add_argument("--port", type=int, help="port (default from config)")
    parser.add_argument("--no-browser", action="store_true", help="do not open the kiosk window")
    parser.add_argument("--no-camera", action="store_true", help="disable camera, gestures, faces, fitness")
    parser.add_argument("--no-voice", action="store_true", help="disable microphone and speech")
    parser.add_argument("--log-level", help="DEBUG, INFO, WARNING (default from config)")
    parser.add_argument("--version", action="version", version=f"mirror {__version__}")
    args = parser.parse_args(argv)

    settings = load_settings(args.config)
    if args.host:
        settings.server.host = args.host
    if args.port:
        settings.server.port = args.port

    level = (args.log_level or settings.app.log_level).upper()
    logging.basicConfig(level=getattr(logging, level, logging.INFO),
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "httpcore", "uvicorn.error", "websockets"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    from mirror.app import Engine
    engine = Engine(settings, enable_camera=False if args.no_camera else None,
                    enable_voice=False if args.no_voice else None,
                    open_browser=False if args.no_browser else None)
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(engine.run())
    return 0


if __name__ == "__main__":
    sys.exit(main())
