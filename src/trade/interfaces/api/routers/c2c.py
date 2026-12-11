"""C2C (P2P) quotes: what you pay to buy and what you receive to sell."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from trade.application.services.c2c_service import C2CError, C2CService
from trade.interfaces.api.dependencies import c2c_service
from trade.interfaces.api.schemas import C2CQuotesResponse

router = APIRouter(prefix="/c2c", tags=["c2c"])
logger = logging.getLogger("trade.c2c")


@router.get("/quotes", response_model=C2CQuotesResponse, summary="C2C buy/sell quotes")
def quotes(payment: str = Query("all", max_length=40, description="all、aliPay、wxPay、bank"),
           amount: Decimal | None = Query(None, gt=0, le=Decimal("100000000"),
                                          description="单笔法币金额（CNY），按限额过滤"),
           limit: int = Query(10, ge=1, le=50),
           service: C2CService = Depends(c2c_service)) -> dict[str, Any]:
    """USDT/CNY advertisements split into the buy side and the sell side."""
    try:
        return service.snapshot(payment=payment, amount=amount, limit=limit)
    except C2CError as exc:
        logger.warning("c2c quotes failed: %s", exc)
        raise HTTPException(status_code=502, detail="C2C 报价获取失败，请稍后重试") from exc
