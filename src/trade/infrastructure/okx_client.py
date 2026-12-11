"""Small synchronous OKX v5 REST client with optional HTTP proxy support."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from http.client import IncompleteRead
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request

from trade.infrastructure.config import OkxConfig
from trade.infrastructure.transport import Transport


class OkxApiError(RuntimeError):
    """Raised when OKX returns a non-zero ``code`` or HTTP error."""

    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


def _timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _first_row(result: Mapping[str, Any]) -> dict[str, Any]:
    rows = result.get("data", [])
    return rows[0] if rows else {}


class OkxClient:
    def __init__(self, config: OkxConfig, *, transport: Transport | None = None):
        self.config = config
        # Proxy rules live in Transport: a configured URL is used while it
        # answers, "none/direct/off" forces a direct connection, and an empty
        # value leaves discovery to urllib (HTTP_PROXY / HTTPS_PROXY).
        self.transport = transport or Transport(config.proxy)
        # May be replaced (tests, custom openers); otherwise the transport
        # decides between the configured proxy, discovery and direct access.
        self._opener_override = None

    @property
    def _opener(self):
        return self._opener_override or self.transport.opener()

    @_opener.setter
    def _opener(self, opener) -> None:
        self._opener_override = opener

    def _headers(self, method: str, path: str, body: str = "", authenticated: bool = False) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "User-Agent": "trade-platform/1.0"}
        if authenticated:
            timestamp = _timestamp()
            prehash = timestamp + method.upper() + path + body
            digest = hmac.new(self.config.secret_key.encode(), prehash.encode(), hashlib.sha256).digest()
            headers.update({
                "OK-ACCESS-KEY": self.config.api_key,
                "OK-ACCESS-SIGN": base64.b64encode(digest).decode(),
                "OK-ACCESS-TIMESTAMP": timestamp,
                "OK-ACCESS-PASSPHRASE": self.config.passphrase,
            })
        return headers

    def request(self, method: str, path: str, *, params: Mapping[str, Any] | None = None,
                payload: Mapping[str, Any] | None = None, authenticated: bool = False) -> dict[str, Any]:
        if authenticated and not all((self.config.api_key, self.config.secret_key, self.config.passphrase)):
            raise ValueError("authenticated OKX requests need api_key, secret_key, and passphrase")
        query = urlencode([(key, value) for key, value in (params or {}).items() if value is not None])
        request_path = path + ("?" + query if query else "")
        body = json.dumps(payload or {}, separators=(",", ":"), ensure_ascii=False) if method.upper() != "GET" else ""
        url = self.config.base_url.rstrip("/") + request_path
        request = Request(url, data=body.encode() if body else None, method=method.upper(), headers=self._headers(method, request_path, body, authenticated))
        try:
            with self._opener.open(request, timeout=self.config.timeout_seconds) as response:
                result = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8", errors="replace")
            finally:
                exc.close()
            message = f"request {method} {path} failed: HTTP {exc.code} {exc.reason}"
            if detail:
                message += f": {detail}"
            raise OkxApiError(message, retryable=exc.code == 429 or exc.code >= 500) from exc
        except (URLError, TimeoutError, ConnectionError, IncompleteRead, json.JSONDecodeError, UnicodeDecodeError) as exc:
            self.transport.mark_failure()
            raise OkxApiError(f"request {method} {path} failed: {exc}", retryable=True) from exc
        if not isinstance(result, dict):
            raise OkxApiError(f"invalid JSON response for {method} {path}", retryable=True)
        if str(result.get("code", "0")) != "0":
            raise OkxApiError(
                f"OKX error {result.get('code')}: {result.get('msg', result)}",
                retryable=str(result.get("code")) in {"50004", "50011", "50013", "50026", "50040", "50061"},
            )
        return result

    @staticmethod
    def _parse_candles(data: list[Any]) -> list[dict[str, Any]]:
        rows = []
        for row in reversed(data):
            if len(row) < 9:
                continue
            rows.append({
                "ts": int(row[0]), "open": float(row[1]), "high": float(row[2]), "low": float(row[3]),
                "close": float(row[4]), "volume": float(row[5]), "volume_currency": float(row[6]),
                "volume_quote": float(row[7]), "confirm": int(row[8]),
            })
        return rows

    def candles(self, inst_id: str, bar: str = "1m", limit: int = 200) -> list[dict[str, Any]]:
        """Newest candles. The public endpoint returns at most 300 rows."""
        result = self.request("GET", "/api/v5/market/candles",
                              params={"instId": inst_id, "bar": bar, "limit": min(limit, 300)})
        return self._parse_candles(result.get("data", []))

    def history_candles(self, inst_id: str, bar: str = "1m", limit: int = 300,
                        *, after_ts: int | None = None) -> list[dict[str, Any]]:
        """Older candles from history-candles, paged with an after cursor."""
        params: dict[str, Any] = {"instId": inst_id, "bar": bar, "limit": min(limit, 300)}
        if after_ts is not None:
            params["after"] = str(after_ts)
        result = self.request("GET", "/api/v5/market/history-candles", params=params)
        return self._parse_candles(result.get("data", []))

    def order_book(self, inst_id: str, size: int = 20) -> dict[str, Any]:
        result = self.request("GET", "/api/v5/market/books", params={"instId": inst_id, "sz": min(size, 400)})
        return result.get("data", [{}])[0]

    def open_interest(self, inst_id: str) -> dict[str, Any]:
        result = self.request("GET", "/api/v5/public/open-interest",
                              params={"instType": "SWAP", "instId": inst_id})
        return _first_row(result)

    def funding_rate(self, inst_id: str) -> dict[str, Any]:
        result = self.request("GET", "/api/v5/public/funding-rate", params={"instId": inst_id})
        return _first_row(result)

    def instruments(self, inst_type: str = "SWAP") -> list[dict[str, Any]]:
        """Tradable instruments of one type; public, no credentials needed."""
        result = self.request("GET", "/api/v5/public/instruments",
                              params={"instType": inst_type})
        return list(result.get("data", []))

    def mark_price(self, inst_id: str) -> dict[str, Any]:
        result = self.request("GET", "/api/v5/public/mark-price",
                              params={"instType": "SWAP", "instId": inst_id})
        return _first_row(result)

    def index_ticker(self, index_inst_id: str) -> dict[str, Any]:
        result = self.request("GET", "/api/v5/market/index-tickers", params={"instId": index_inst_id})
        return _first_row(result)

    def recent_trades(self, inst_id: str, limit: int = 500) -> list[dict[str, Any]]:
        result = self.request("GET", "/api/v5/market/trades",
                              params={"instId": inst_id, "limit": min(limit, 500)})
        rows = []
        for row in result.get("data", []):
            try:
                rows.append({
                    "inst_id": row.get("instId", inst_id),
                    "trade_id": str(row["tradeId"]),
                    "price": float(row["px"]),
                    "size": float(row["sz"]),
                    "side": row["side"],
                    "timestamp": int(row["ts"]),
                })
            except (KeyError, TypeError, ValueError):
                continue
        return sorted(rows, key=lambda trade: trade["timestamp"])

    def liquidation_orders(self, inst_id: str, limit: int = 100) -> list[dict[str, Any]]:
        inst_family = "-".join(inst_id.split("-")[:2])
        result = self.request("GET", "/api/v5/public/liquidation-orders",
                              params={"instType": "SWAP", "instFamily": inst_family,
                                      "state": "filled", "limit": min(limit, 100)})
        return result.get("data", [])

    def account_balance(self) -> dict[str, Any]:
        return self.request("GET", "/api/v5/account/balance", authenticated=True).get("data", [{}])[0]

    def pending_orders(self, *, inst_id: str | None = None, ord_type: str | None = None) -> list[dict[str, Any]]:
        result = self.request("GET", "/api/v5/trade/orders-pending",
                              params={"instId": inst_id, "ordType": ord_type}, authenticated=True)
        return result.get("data", [])

    def order(self, inst_id: str, ord_id: str | None = None, cl_ord_id: str | None = None) -> dict[str, Any]:
        result = self.request("GET", "/api/v5/trade/order",
                              params={"instId": inst_id, "ordId": ord_id, "clOrdId": cl_ord_id}, authenticated=True)
        return result.get("data", [{}])[0]

    def cancel_order(self, inst_id: str, *, ord_id: str | None = None, cl_ord_id: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"instId": inst_id}
        if ord_id:
            payload["ordId"] = ord_id
        if cl_ord_id:
            payload["clOrdId"] = cl_ord_id
        if len(payload) == 1:
            raise ValueError("ord_id or cl_ord_id is required")
        return self.request("POST", "/api/v5/trade/cancel-order", payload=payload, authenticated=True)

    def set_leverage(self, inst_id: str, lever: str, *, mgn_mode: str = "cross", pos_side: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"instId": inst_id, "lever": str(lever), "mgnMode": mgn_mode}
        if pos_side:
            payload["posSide"] = pos_side
        return self.request("POST", "/api/v5/account/set-leverage", payload=payload, authenticated=True)

    def place_order(self, *, inst_id: str, td_mode: str, side: str, ord_type: str, size: str,
                    price: float | None = None, pos_side: str | None = None,
                    reduce_only: bool = False, attach_algo: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "instId": inst_id, "tdMode": td_mode, "side": side, "ordType": ord_type, "sz": str(size),
        }
        if price is not None:
            payload["px"] = str(price)
        if pos_side:
            payload["posSide"] = pos_side
        if reduce_only:
            payload["reduceOnly"] = "true"
        if attach_algo:
            payload["attachAlgoOrds"] = attach_algo
        return self.request("POST", "/api/v5/trade/order", payload=payload, authenticated=True)

    def place_algo_order(self, *, inst_id: str, td_mode: str, side: str, ord_type: str, size: str,
                         trigger_price: float | None = None, order_price: float | None = None,
                         stop_loss_price: float | None = None, take_profit_price: float | None = None,
                         pos_side: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "instId": inst_id, "tdMode": td_mode, "side": side, "ordType": ord_type, "sz": str(size),
        }
        if trigger_price is not None:
            payload["triggerPx"] = str(trigger_price)
            payload["orderPx"] = str(order_price) if order_price is not None else "-1"
        if stop_loss_price is not None:
            payload["slTriggerPx"] = str(stop_loss_price)
            payload["slOrdPx"] = str(order_price) if order_price is not None else "-1"
        if take_profit_price is not None:
            payload["tpTriggerPx"] = str(take_profit_price)
            payload["tpOrdPx"] = str(order_price) if order_price is not None else "-1"
        if pos_side:
            payload["posSide"] = pos_side
        return self.request("POST", "/api/v5/trade/order-algo", payload=payload, authenticated=True)

    def order_from_config(self, inst_id: str, trade: Any) -> dict[str, Any]:
        """Place the configured order, including optional attached TP/SL."""
        if trade.leverage:
            self.set_leverage(inst_id, trade.leverage, mgn_mode=trade.td_mode, pos_side=trade.pos_side)
        if trade.ord_type in {"trigger", "conditional", "oco", "move_order_stop"}:
            return self.place_algo_order(
                inst_id=inst_id, td_mode=trade.td_mode, side=trade.side, ord_type=trade.ord_type,
                size=trade.size, trigger_price=trade.trigger_price, order_price=trade.price,
                stop_loss_price=trade.stop_loss_price, take_profit_price=trade.take_profit_price,
                pos_side=trade.pos_side,
            )
        attached = None
        if trade.stop_loss_price is not None or trade.take_profit_price is not None:
            attached = [{
                **({"slTriggerPx": str(trade.stop_loss_price), "slOrdPx": "-1"} if trade.stop_loss_price is not None else {}),
                **({"tpTriggerPx": str(trade.take_profit_price), "tpOrdPx": "-1"} if trade.take_profit_price is not None else {}),
            }]
        return self.place_order(inst_id=inst_id, td_mode=trade.td_mode, side=trade.side, ord_type=trade.ord_type,
                                size=trade.size, price=trade.price, pos_side=trade.pos_side,
                                reduce_only=trade.reduce_only, attach_algo=attached)
