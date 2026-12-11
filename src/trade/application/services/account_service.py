"""Read-only account and order queries.

No endpoint in this module can place, amend or cancel an order. Trading actions
stay in the explicit, confirm-gated CLI path.
"""

from __future__ import annotations

import time
from threading import Lock
from typing import Any

from trade.infrastructure.config import AppConfig
from trade.infrastructure.okx_client import OkxApiError, OkxClient


class AccountNotConfigured(RuntimeError):
    """The API was asked for account data without complete credentials."""


class AccountUnavailable(RuntimeError):
    """The exchange rejected or failed an account query."""


class AccountService:
    def __init__(self, config: AppConfig, *, client: OkxClient | None = None,
                 cache_seconds: float = 10.0):
        self.config = config
        self.client = client or OkxClient(config.okx)
        self.cache_seconds = max(0.0, cache_seconds)
        self._lock = Lock()
        self._at = 0.0
        self._value: dict[str, Any] | None = None

    def _guard(self) -> None:
        if not self.config.okx.configured:
            raise AccountNotConfigured("OKX API credentials are not configured")

    def summary(self, *, force: bool = False) -> dict[str, Any]:
        self._guard()
        now = time.monotonic()
        with self._lock:
            if self._value is not None and not force and now - self._at < self.cache_seconds:
                return self._value
            try:
                balance = self.client.account_balance()
                positions = self.client.request(
                    "GET", "/api/v5/account/positions",
                    params={"instType": "SWAP"}, authenticated=True,
                ).get("data", [])
            except (OkxApiError, OSError, ValueError) as exc:
                raise AccountUnavailable(str(exc)) from exc
            details = balance.get("details") or []
            usdt = next((row for row in details if row.get("ccy") == "USDT"), {})
            payload = {
                "configured": True,
                "total_equity": _number(balance.get("totalEq")),
                "usdt_equity": _number(usdt.get("eq")),
                "adjusted_equity": _number(balance.get("adjEq")),
                "updated_at": balance.get("uTime"),
                "balances": [
                    {"currency": row.get("ccy"), "equity": _number(row.get("eq")),
                     "available": _number(row.get("availBal"))}
                    for row in details if _number(row.get("eq"))
                ],
                "positions": [
                    {
                        "inst_id": row.get("instId"),
                        "side": row.get("posSide"),
                        "contracts": _number(row.get("pos")),
                        "average_price": _number(row.get("avgPx")),
                        "mark_price": _number(row.get("markPx")),
                        "unrealised_pnl": _number(row.get("upl")),
                        "leverage": row.get("lever"),
                    }
                    for row in positions if _number(row.get("pos")) not in (None, 0.0)
                ],
            }
            self._value = payload
            self._at = now
            return payload

    def pending_orders(self) -> list[dict[str, Any]]:
        self._guard()
        try:
            return self.client.pending_orders()
        except (OkxApiError, OSError, ValueError) as exc:
            raise AccountUnavailable(str(exc)) from exc


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
