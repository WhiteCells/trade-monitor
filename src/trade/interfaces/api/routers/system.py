"""Health, system status and sanitized configuration."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request

from trade.infrastructure.config import AppConfig
from trade.interfaces.api.dependencies import app_config, collector_status
from trade.interfaces.api.schemas import ConfigResponse, HealthResponse, SystemStatus

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse, summary="Liveness probe")
def health(request: Request) -> HealthResponse:
    started = float(getattr(request.app.state, "started_at", time.time()))
    return HealthResponse(
        status="ok",
        version=request.app.version,
        uptime_seconds=round(max(0.0, time.time() - started), 1),
        time=datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
    )


@router.get("/system/status", response_model=SystemStatus, summary="Collector and runtime status")
def system_status(request: Request) -> dict[str, Any]:
    collector = collector_status(request)
    return {
        "version": request.app.version,
        "server_time": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "collector": collector,
    }


@router.get("/config", response_model=ConfigResponse, summary="Sanitized configuration")
def configuration(config: AppConfig = Depends(app_config)) -> dict[str, Any]:
    return {
        "market": {
            "instruments": list(config.market.instruments),
            "bars": list(config.market.bars),
            "candle_limit": config.market.candle_limit,
        },
        "data": {
            "interval_seconds": config.data.interval_seconds,
        },
        "trade": {
            "td_mode": config.trade.td_mode,
            "side": config.trade.side,
            "ord_type": config.trade.ord_type,
            "size": config.trade.size,
            "taker_fee_rate": config.trade.taker_fee_rate,
            "slippage_rate": config.trade.slippage_rate,
        },
        "strategy": {
            "version": config.strategy.version,
            "account_equity_configured": config.strategy.account_equity is not None,
            "contract_value": config.strategy.contract_value,
            "lot_size": config.strategy.lot_size,
            "risk_per_trade": config.strategy.risk_per_trade,
        },
    }
