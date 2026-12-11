"""Argument parsing and runtime helpers shared by CLI commands."""

from __future__ import annotations

import argparse
import math
import sys
from datetime import UTC, datetime

from trade.infrastructure.config import AppConfig, ConfigError
from trade.infrastructure.logging import configure_logging


def add_config_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", default=None, help="TOML 配置文件路径（默认 config/config.toml）")


def positive_interval(value: str) -> float:
    try:
        interval = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("必须是正数") from exc
    if not math.isfinite(interval) or interval <= 0:
        raise argparse.ArgumentTypeError("必须是正数")
    return interval


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("必须是正整数") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("必须是正整数")
    return number


def history_end(value: str) -> int:
    try:
        end = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if end.tzinfo is None:
            end = end.replace(tzinfo=UTC)
        return int(end.timestamp() * 1000)
    except (ValueError, OverflowError) as exc:
        raise argparse.ArgumentTypeError("请使用 ISO 时间，例如 2026-11-10T00:00:00Z") from exc


def load_config(args: argparse.Namespace) -> AppConfig:
    config = AppConfig.load(getattr(args, "config", None))
    configure_logging(config.logs)
    return config


def fail(message: str, code: int = 2) -> int:
    print(message, file=sys.stderr)
    return code


def instruments_arg(value: str | None, fallback: tuple[str, ...]) -> tuple[str, ...]:
    if not value:
        return fallback
    items = tuple(dict.fromkeys(item.strip().upper() for item in value.split(",") if item.strip()))
    if not items:
        raise ConfigError("--instruments 不能为空")
    return items


def bars_arg(value: str | None, fallback: tuple[str, ...]) -> tuple[str, ...]:
    if not value:
        return fallback
    items = tuple(dict.fromkeys(item.strip() for item in value.split(",") if item.strip()))
    if not items:
        raise ConfigError("--bars 不能为空")
    return items
