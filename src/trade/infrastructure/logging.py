"""Application logging with optional JSON records and file rotation."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from trade.infrastructure.config import LogConfig


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        for key in ("request_id", "path", "method", "status"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(config: LogConfig, *, stream: bool = True) -> None:
    """Install one console handler and one rotating file handler."""
    root = logging.getLogger()
    if getattr(root, "_trade_configured", False):
        return
    level = getattr(logging, config.level.upper(), logging.INFO)
    root.setLevel(level)
    formatter: logging.Formatter
    if config.json:
        formatter = JsonFormatter()
    else:
        formatter = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s - %(message)s")

    if stream:
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        root.addHandler(console)

    try:
        config.root.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            Path(config.root) / "trade.log", maxBytes=10 * 1024 * 1024,
            backupCount=5, encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)
    except OSError:
        # A read-only workspace must not prevent a read-only CLI command.
        pass
    root._trade_configured = True  # type: ignore[attr-defined]
