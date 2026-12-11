"""Local market-data health."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from trade.application.services.market_service import MarketService
from trade.interfaces.api.dependencies import market_service
from trade.interfaces.api.schemas import DataHealthResponse

router = APIRouter(prefix="/data", tags=["data"])
_ALLOWED_BARS = {"1m", "3m", "5m", "15m", "30m", "1H", "2H", "4H", "6H",
                 "12H", "1D", "2D", "3D", "1W", "1M", "3M", "1Y"}


@router.get("/health", response_model=DataHealthResponse, summary="Candle continuity and freshness")
def health(
    bars: str | None = Query(None, max_length=120, description="Comma separated timeframes; defaults to config"),
    service: MarketService = Depends(market_service),
) -> dict[str, Any]:
    selected = tuple(item.strip() for item in bars.split(",") if item.strip()) if bars else None
    if selected and (len(selected) > len(_ALLOWED_BARS) or set(selected) - _ALLOWED_BARS):
        raise HTTPException(status_code=422, detail="包含不支持的数据周期")
    payload = service.data_health(selected)
    payload.pop("root", None)
    payload["errors"] = ["读取部分本地数据失败" for _ in payload.get("errors", [])]
    return payload
