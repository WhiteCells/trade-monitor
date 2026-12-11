"""Searchable list of the exchange's tradable perpetual swaps.

The admin page used to require operators to type an exact instrument id such as
SOL-USDT-SWAP; typing a coin name produced an empty list and looked like the
platform had no contracts at all. This catalog caches OKX's public instrument
list so the page can offer real suggestions and one-click adding.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from trade.infrastructure.okx_client import OkxApiError, OkxClient


class InstrumentCatalog:
    """Cached, filtered view over ``/public/instruments`` (SWAP by default)."""

    def __init__(self, client: OkxClient, *, quote: str = "USDT",
                 cache_seconds: float = 600.0,
                 clock: Callable[[], float] = time.monotonic):
        self.client = client
        self.quote = quote.upper()
        self.cache_seconds = max(0.0, cache_seconds)
        self._clock = clock
        self._rows: list[dict[str, Any]] = []
        self._loaded_at: float | None = None

    def rows(self) -> list[dict[str, Any]]:
        now = self._clock()
        if self._loaded_at is not None and now - self._loaded_at < self.cache_seconds:
            return self._rows
        try:
            raw = self.client.instruments("SWAP")
        except (OkxApiError, OSError, ValueError):
            # A stale catalog still beats an empty one: keep whatever we had.
            return self._rows
        suffix = f"-{self.quote}-SWAP"
        rows: list[dict[str, Any]] = []
        for item in raw:
            inst_id = str(item.get("instId") or "").upper()
            if not inst_id.endswith(suffix) or item.get("state") != "live":
                continue
            rows.append({
                "inst_id": inst_id,
                "base_ccy": str(item.get("ctValCcy") or inst_id.split("-")[0]).upper(),
                "quote_ccy": self.quote,
            })
        rows.sort(key=lambda row: row["inst_id"])
        self._rows = rows
        self._loaded_at = now
        return rows

    def search(self, query: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        """Rows matching *query* on the instrument id or its base currency.

        Exact base-currency hits come first (typing "SOL" leads with SOL-USDT-SWAP),
        then prefix matches, then the rest of the substring matches.
        """
        rows = self.rows()
        text = (query or "").strip().upper()
        if text:
            rows = [row for row in rows
                    if text in row["inst_id"] or text in row["base_ccy"]]

            def rank(row: dict[str, Any]) -> tuple:
                base = row["base_ccy"]
                return (0 if base == text else 1 if base.startswith(text) else 2,
                        row["inst_id"])

            rows = sorted(rows, key=rank)
        return rows[:max(1, limit)]
