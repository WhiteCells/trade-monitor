"""Read-only live account endpoints."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from trade.application.services.account_service import (
    AccountNotConfigured,
    AccountService,
    AccountUnavailable,
)
from trade.infrastructure.config import AppConfig
from trade.interfaces.api.auth import require_admin
from trade.interfaces.api.dependencies import account_service, app_config
from trade.interfaces.api.schemas import AccountSummary

router = APIRouter(prefix="/account", tags=["account"])
logger = logging.getLogger("trade.account")


@router.get("/summary", response_model=AccountSummary, summary="Live balances and positions")
def summary(
    request: Request,
    service: AccountService = Depends(account_service),
    config: AppConfig = Depends(app_config),
) -> dict[str, Any]:
    require_admin(request, config)
    try:
        return service.summary()
    except AccountNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AccountUnavailable as exc:
        logger.warning("account summary request failed: %s", exc)
        raise HTTPException(status_code=502, detail="交易所账户查询失败") from exc


@router.get("/orders", summary="Pending orders")
def orders(
    request: Request,
    service: AccountService = Depends(account_service),
    config: AppConfig = Depends(app_config),
) -> dict[str, Any]:
    require_admin(request, config)
    try:
        return {"pending_orders": service.pending_orders()}
    except AccountNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AccountUnavailable as exc:
        logger.warning("pending orders request failed: %s", exc)
        raise HTTPException(status_code=502, detail="交易所订单查询失败") from exc
