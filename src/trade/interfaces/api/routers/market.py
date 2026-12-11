"""Market overview, instrument detail and candle endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from trade.application.services.instrument_catalog import InstrumentCatalog
from trade.application.services.market_service import MarketService
from trade.interfaces.api.dependencies import (
    collector_status,
    instrument_catalog,
    market_service,
)
from trade.interfaces.api.schemas import (
    CandlesResponse,
    CatalogInstrument,
    FeaturesResponse,
    InstrumentSummary,
    OverviewResponse,
)

router = APIRouter(prefix="/market", tags=["market"])
_INSTRUMENT_ID_PATTERN = r"^[A-Za-z0-9]{1,20}-[A-Za-z0-9]{1,20}-SWAP$"
_BAR_PATTERN = r"^(1m|3m|5m|15m|30m|1H|2H|4H|6H|12H|1D|2D|3D|1W|1M|3M|1Y)$"


@router.get("/overview", response_model=OverviewResponse, summary="Basket overview")
def overview(request: Request, service: MarketService = Depends(market_service)) -> dict[str, Any]:
    payload = service.overview()
    payload["collector"] = collector_status(request)
    return payload


@router.get("/catalog", response_model=list[CatalogInstrument],
            summary="Search tradable perpetual swaps")
def catalog(q: str | None = Query(None, max_length=20, description="币种或合约 ID 片段"),
            limit: int = Query(20, ge=1, le=50),
            service: InstrumentCatalog = Depends(instrument_catalog)) -> list[dict[str, Any]]:
    """OKX 上可交易的永续合约，用于后台新增合约时的搜索提示。"""
    return service.search(q, limit)


@router.get("/instruments", response_model=list[InstrumentSummary], summary="Instrument summaries")
def instruments(service: MarketService = Depends(market_service)) -> list[dict[str, Any]]:
    return service.overview()["instruments"]


@router.get("/instruments/{inst_id}", response_model=InstrumentSummary, summary="One instrument")
def instrument(
    inst_id: str = Path(pattern=_INSTRUMENT_ID_PATTERN),
    service: MarketService = Depends(market_service),
) -> dict[str, Any]:
    row = service.instrument_summary(inst_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"instrument not found: {inst_id}")
    return row


@router.get("/instruments/{inst_id}/candles", response_model=CandlesResponse,
            summary="Candles for one timeframe")
def candles(
    inst_id: str = Path(pattern=_INSTRUMENT_ID_PATTERN),
    bar: str = Query("1H", pattern=_BAR_PATTERN, description="Supported candle timeframe"),
    limit: int = Query(300, ge=1, le=1500),
    service: MarketService = Depends(market_service),
) -> dict[str, Any]:
    try:
        rows = service.candles(inst_id, bar, limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not rows:
        raise HTTPException(status_code=404, detail=f"no candles for {inst_id} {bar}")
    return {"inst_id": inst_id.upper(), "bar": bar, "candles": rows}


@router.get("/instruments/{inst_id}/features", response_model=FeaturesResponse,
            summary="Latest multi-timeframe features")
def features(
    inst_id: str = Path(pattern=_INSTRUMENT_ID_PATTERN),
    service: MarketService = Depends(market_service),
) -> dict[str, Any]:
    payload = service.features(inst_id)
    if not payload["bars"] and service.instrument_summary(inst_id) is None:
        raise HTTPException(status_code=404, detail=f"instrument not found: {inst_id}")
    return payload
