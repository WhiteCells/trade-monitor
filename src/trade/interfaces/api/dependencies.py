"""FastAPI dependencies backed by application state."""

from __future__ import annotations

from typing import Any

from fastapi import Request

from trade.application.services.account_service import AccountService
from trade.application.services.c2c_service import C2CService
from trade.application.services.collector_manager import CollectorManager
from trade.application.services.instrument_catalog import InstrumentCatalog
from trade.application.services.market_service import MarketService
from trade.application.services.settings_service import SettingsService
from trade.infrastructure.config import AppConfig


def app_config(request: Request) -> AppConfig:
    return request.app.state.config


def market_service(request: Request) -> MarketService:
    return request.app.state.market


def account_service(request: Request) -> AccountService:
    return request.app.state.account


def settings_service(request: Request) -> SettingsService:
    return request.app.state.settings


def c2c_service(request: Request) -> C2CService:
    return request.app.state.c2c


def instrument_catalog(request: Request) -> InstrumentCatalog:
    return request.app.state.catalog


def collector_status(request: Request) -> dict[str, Any]:
    manager: CollectorManager | None = getattr(request.app.state, "collector", None)
    if manager is None:
        return {"enabled": False, "running": False, "bar": None, "instruments": 0,
                "last_run_at": None, "last_written": 0, "last_error": None,
                "consecutive_failures": 0, "generation": 1}
    status = manager.status()
    status.pop("root", None)
    if status.get("last_error"):
        status["last_error"] = "采集异常，详细信息仅记录在服务端"
    return status
