"""Validate, persist and apply the web-editable runtime settings.

Only market, data cadence, trade presets and strategy risk fields are accepted.
Values are stored separately from connection credentials and infrastructure
settings. Collection changes hot-apply to the running collector.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from pathlib import Path
from threading import Lock
from typing import Any

from trade.application.services.collector_manager import CollectorManager
from trade.application.services.market_service import MarketService
from trade.infrastructure.config import (
    RUNTIME_OVERRIDE_KEYS,
    SUPPORTED_STRATEGIES,
    AppConfig,
    ConfigError,
    merge_overrides,
    read_runtime_overrides,
    resolve_overrides,
    runtime_override_path,
    write_runtime_overrides,
)

logger = logging.getLogger("trade.admin")

# Timeframes OKX serves natively for market/candles.
NATIVE_BARS: tuple[str, ...] = (
    "1m", "3m", "5m", "15m", "30m", "1H", "2H", "4H", "6H", "12H", "1D",
    "2D", "3D", "1W", "1M", "3M",
)
# Aggregated locally from another timeframe.
DERIVED_BARS: dict[str, tuple[str, str]] = {
    "1Y": ("1M", "每年由 12 根月线聚合，只保留完整年份"),
}
MIN_INTERVAL = 1.0
MAX_INTERVAL = 300.0
MAX_INSTRUMENTS = 60
_INSTRUMENT_ID = re.compile(r"^[A-Z0-9]{1,20}-[A-Z0-9]{1,20}-SWAP$")


class SettingsError(ValueError):
    """A requested setting is invalid; nothing was changed."""


def available_bars() -> list[dict[str, Any]]:
    rows = [{"value": bar, "derived": False, "note": None} for bar in NATIVE_BARS]
    rows.extend(
        {"value": bar, "derived": True, "note": note}
        for bar, (_, note) in DERIVED_BARS.items()
    )
    return rows


def _normalise_ids(values: list[str] | None, fallback: Sequence[str]) -> list[str]:
    if values is None:
        return list(fallback)
    cleaned = [item.strip().upper() for item in values if item and item.strip()]
    # Keep order, drop duplicates; an empty selection keeps the current basket.
    unique = list(dict.fromkeys(cleaned))
    return unique or list(fallback)


def _normalise_bars(values: list[str] | None, fallback: tuple[str, ...]) -> list[str]:
    if values is None:
        return list(fallback)
    cleaned = [item.strip() for item in values if item and item.strip()]
    unique = list(dict.fromkeys(cleaned))
    return unique or list(fallback)


class SettingsService:
    def __init__(self, config: AppConfig, *, collector: CollectorManager,
                 market: MarketService, path: Path | None = None):
        self._lock = Lock()
        self._market = market
        self._collector = collector
        self.path = Path(path) if path else runtime_override_path(config.data.root)
        self._stored = read_runtime_overrides(self.path)
        self._config = self._compose(config, self._stored)

    # -------------------------------------------------------------- mapping
    def _compose(self, config: AppConfig, overrides: dict[str, Any]) -> AppConfig:
        dynamic = {section: values for section, values in overrides.items()
                   if section in RUNTIME_OVERRIDE_KEYS}
        return resolve_overrides(config, dynamic)

    @property
    def config(self) -> AppConfig:
        with self._lock:
            return self._config

    def public(self) -> dict[str, Any]:
        config = self.config
        collector = self._collector.status()
        collector.pop("root", None)
        if collector.get("last_error"):
            collector["last_error"] = "采集异常，详细信息仅记录在服务端"
        return {
            "market": {
                "instruments": list(config.market.instruments),
                "bars": list(config.market.bars),
                "candle_limit": config.market.candle_limit,
            },
            "data": {"interval_seconds": config.data.interval_seconds},
            "trade": {
                "td_mode": config.trade.td_mode,
                "side": config.trade.side,
                "ord_type": config.trade.ord_type,
                "size": config.trade.size,
                "cost": config.trade.cost,
                "price": config.trade.price,
                "leverage": config.trade.leverage,
                "trigger_price": config.trade.trigger_price,
                "stop_loss_price": config.trade.stop_loss_price,
                "take_profit_price": config.trade.take_profit_price,
                "taker_fee_rate": config.trade.taker_fee_rate,
                "slippage_rate": config.trade.slippage_rate,
                "reduce_only": config.trade.reduce_only,
                "pos_side": config.trade.pos_side,
            },
            "strategy": {
                "version": config.strategy.version,
                "account_equity_configured": config.strategy.account_equity is not None,
                "contract_value": config.strategy.contract_value,
                "lot_size": config.strategy.lot_size,
                "risk_per_trade": config.strategy.risk_per_trade,
            },
            "collector": collector,
            "limits": {
                "bars": available_bars(),
                "min_interval_seconds": MIN_INTERVAL,
                "max_interval_seconds": MAX_INTERVAL,
                "max_instruments": MAX_INSTRUMENTS,
                "strategies": list(SUPPORTED_STRATEGIES),
            },
            "updated_at": self._collector.last_reload_at,
        }

    # --------------------------------------------------------------- update
    def update(self, payload: dict[str, Any], config: AppConfig) -> dict[str, Any]:
        """Validate, persist and hot-apply a change. Raises SettingsError."""
        if set(payload) - RUNTIME_OVERRIDE_KEYS.keys():
            raise SettingsError("请求包含不支持的设置项")
        market_in = dict(payload.get("market") or {})
        data_in = dict(payload.get("data") or {})
        trade_in = dict(payload.get("trade") or {})
        strategy_in = dict(payload.get("strategy") or {})
        for section, values in (("market", market_in), ("data", data_in),
                                ("trade", trade_in), ("strategy", strategy_in)):
            if section not in RUNTIME_OVERRIDE_KEYS or set(values) - RUNTIME_OVERRIDE_KEYS[section]:
                raise SettingsError("请求包含不支持的设置项")
        instruments = _normalise_ids(market_in.get("instruments", list(config.market.instruments)),
                                     config.market.instruments)
        if any(
            not _INSTRUMENT_ID.fullmatch(item) for item in instruments
        ):
            raise SettingsError("合约格式无效")
        if len(instruments) > MAX_INSTRUMENTS:
            raise SettingsError(f"最多同时采集 {MAX_INSTRUMENTS} 个标的")
        bars = _normalise_bars(market_in.get("bars", list(config.market.bars)), config.market.bars)
        unknown = [bar for bar in bars if bar not in NATIVE_BARS and bar not in DERIVED_BARS]
        if unknown:
            raise SettingsError(f"不支持的周期：{', '.join(unknown)}")

        candle_limit = int(market_in.get("candle_limit", config.market.candle_limit))
        if not 1 <= candle_limit <= 300:
            raise SettingsError("K 线数量必须在 1 到 300 之间")

        interval_raw = data_in.get("interval_seconds")
        interval = float(config.data.interval_seconds if interval_raw is None else interval_raw)
        if not MIN_INTERVAL <= interval <= MAX_INTERVAL:
            raise SettingsError(f"刷新间隔必须在 {MIN_INTERVAL:g}–{MAX_INTERVAL:g} 秒之间")
        if not interval.is_integer():
            raise SettingsError("刷新间隔须为整数秒")
        candidate_overrides = merge_overrides(self._stored, {
            "market": {
                "instruments": instruments, "bars": bars,
                "candle_limit": candle_limit,
            },
            "data": {"interval_seconds": interval},
            "trade": trade_in,
            "strategy": strategy_in,
        })
        try:
            candidate = resolve_overrides(config, candidate_overrides)
        except ConfigError as exc:
            raise SettingsError(str(exc)) from exc

        with self._lock:
            changed = {key: candidate_overrides.get(key, {}) for key in RUNTIME_OVERRIDE_KEYS}
            try:
                write_runtime_overrides(changed, self.path)
            except OSError as exc:
                logger.exception("runtime settings could not be persisted")
                raise SettingsError("设置暂时无法保存，请检查服务端运行状态") from exc
            self._stored = candidate_overrides
            self._config = candidate
            applied = self._collector.apply(candidate)

        self._market.reset_caches(candidate)
        logger.info(
            "settings updated: %d instruments, %d timeframes, %.1fs interval (generation %s)",
            len(applied["instruments"]), len(applied["bars"]),
            applied["interval_seconds"], applied["generation"],
        )
        response = self.public()
        response["applied"] = applied
        return response
