"""Server-sent events for the live dashboard.

The collector already refreshes its snapshot every second; pushing that snapshot
over one long-lived connection keeps the dashboard on the server's clock and
removes the 1s polling loop from every open browser tab.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from trade.interfaces.api.dependencies import collector_status, market_service

router = APIRouter(prefix="/stream", tags=["stream"])

_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def _overview_payload(request: Request) -> dict[str, Any]:
    """Same payload as GET /market/overview, built off the event loop."""
    payload = market_service(request).overview()
    payload["collector"] = collector_status(request)
    return payload


def _interval(request: Request) -> float:
    """Push at the collection cadence, clamped so a long interval still feels live."""
    config = request.app.state.config
    return max(1.0, min(5.0, float(config.data.interval_seconds)))


async def overview_events(request: Request, *, max_events: int | None = None) -> AsyncIterator[str]:
    """Yield the market overview as SSE frames until the client disconnects."""
    interval = _interval(request)
    count = 0
    yield "retry: 3000\n\n"
    while True:
        if await request.is_disconnected():
            break
        try:
            payload = await run_in_threadpool(_overview_payload, request)
        except Exception:  # noqa: BLE001 - a bad read must not end the stream
            payload = None
        if payload is None:
            yield ": keep-alive\n\n"
        else:
            yield f"id: {count}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
        count += 1
        if max_events is not None and count >= max_events:
            break
        await asyncio.sleep(interval)


@router.get("/overview", summary="Market overview pushed as server-sent events")
async def overview_stream(request: Request) -> StreamingResponse:
    return StreamingResponse(overview_events(request), media_type="text/event-stream",
                             headers=_HEADERS)
