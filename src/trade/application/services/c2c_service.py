"""Cached C2C quote snapshots for the dashboard.

The C2C client talks to OKX's public web endpoint (no API key). The dashboard
polls a few seconds apart, so one shared snapshot is cached and reused instead
of letting every request hit the exchange.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from decimal import Decimal
from threading import Lock
from typing import Any

from trade.infrastructure.c2c import C2CClient, C2CError
from trade.infrastructure.config import OkxConfig


class C2CService:
    def __init__(self, config: OkxConfig, *, client: C2CClient | None = None,
                 cache_seconds: float = 5.0, limit: int = 10,
                 clock: Callable[[], float] = time.monotonic):
        self.client = client or C2CClient(config)
        self.cache_seconds = max(0.0, cache_seconds)
        self.limit = max(1, min(50, limit))
        self._clock = clock
        self._lock = Lock()
        self._snapshot: dict[str, Any] | None = None
        self._fetched_at: float | None = None

    def snapshot(self, *, base: str = "USDT", quote: str = "CNY", payment: str = "all",
                 amount: Decimal | None = None, limit: int | None = None) -> dict[str, Any]:
        """Return a fresh-enough snapshot; raises C2CError when the exchange fails."""
        limit = self.limit if limit is None else max(1, min(50, limit))
        key = (base.upper(), quote.upper(), payment, str(amount), limit)
        with self._lock:
            now = self._clock()
            cached = self._snapshot
            if (cached is not None and cached.get("_key") == key
                    and self._fetched_at is not None
                    and now - self._fetched_at < self.cache_seconds):
                return {k: v for k, v in cached.items() if k != "_key"}
            payments = () if payment.lower() == "all" else (payment,)
            snapshot = self.client.snapshot(base=base, quote=quote, side="both",
                                            amount=amount, payments=payments, limit=limit)
            self._snapshot = {**snapshot, "_key": key}
            self._fetched_at = now
            return snapshot


__all__ = ["C2CService", "C2CError"]
