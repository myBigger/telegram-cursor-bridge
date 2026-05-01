"""Structured logging to stderr + optional file."""

from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path
from typing import Any, Optional


def setup_logging(log_dir: Optional[Path]) -> logging.Logger:
    log = logging.getLogger("bridge")
    log.setLevel(logging.INFO)
    log.handlers.clear()

    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    sh = logging.StreamHandler(sys.stderr)
    sh.setFormatter(fmt)
    log.addHandler(sh)

    if log_dir:
        log_dir.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(log_dir / "daemon.log", encoding="utf-8")
        fh.setFormatter(fmt)
        log.addHandler(fh)

    return log


def audit(log: logging.Logger, event: str, **fields: Any) -> None:
    payload = {"ts": time.time(), "event": event, **fields}
    log.info("AUDIT %s", json.dumps(payload, ensure_ascii=False, default=str))
