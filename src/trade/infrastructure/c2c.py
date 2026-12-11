"""Poll OKX's public C2C web quotes without API credentials."""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from http.client import HTTPException
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request

from trade.infrastructure.config import OkxConfig
from trade.infrastructure.storage import utc_now
from trade.infrastructure.transport import Transport


class C2CError(RuntimeError):
    """A quote request failed or the web API returned an unexpected payload."""


class C2CClient:
    def __init__(self, config: OkxConfig, *, transport: Transport | None = None):
        self.config = config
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

    def _request(self, params: dict[str, str]) -> dict[str, Any]:
        url = self.config.base_url.rstrip("/") + "/v3/c2c/tradingOrders/books?" + urlencode(params)
        request = Request(url, headers={
            "User-Agent": "Mozilla/5.0 (compatible; trade-c2c/1.0)",
            "Accept": "application/json",
            "Referer": self.config.base_url.rstrip("/") + "/p2p-markets/",
        })
        try:
            with self._opener.open(request, timeout=self.config.timeout_seconds) as response:
                result = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, OSError, HTTPException, ValueError) as exc:
            self.transport.mark_failure()
            raise C2CError(f"C2C 请求失败：{exc}") from exc
        if not isinstance(result, dict) or "code" not in result:
            raise C2CError("C2C 返回格式异常：缺少 code")
        if str(result["code"]) != "0":
            raise C2CError(f"OKX C2C 错误 {result['code']}：{result.get('msg', '')}")
        data = result.get("data")
        if not isinstance(data, dict):
            raise C2CError("C2C 返回格式异常：data 应为对象")
        return data

    def snapshot(self, *, base: str = "USDT", quote: str = "CNY", side: str = "both",
                 amount: Decimal | None = None, payments: tuple[str, ...] = (),
                 limit: int = 10) -> dict[str, Any]:
        if side not in {"buy", "sell", "both"}:
            raise ValueError("side must be buy, sell, or both")
        if amount is not None and (not amount.is_finite() or amount <= 0):
            raise ValueError("amount must be a finite positive Decimal")
        if limit <= 0:
            raise ValueError("limit must be positive")
        # API directions describe the maker; the CLI describes the taker (you).
        maker_sides = {"buy": "sell", "sell": "buy"}
        params = {
            "baseCurrency": base.lower(), "quoteCurrency": quote.lower(),
            "side": "all" if side == "both" else maker_sides[side],
            "paymentMethod": ",".join(payments) or "all", "userType": "all",
            "showTrade": "false", "showFollow": "false",
            "showAlreadyTraded": "false", "isAbleFilter": "false",
        }
        if amount is not None:
            params["quoteMinAmountPerOrder"] = format(amount, "f")
        data = self._request(params)
        snapshot: dict[str, Any] = {
            "collected_at": utc_now(), "base_currency": base.upper(), "quote_currency": quote.upper(),
            "amount": format(amount, "f") if amount is not None else None,
            "payment_methods": list(payments), "matched_counts": {}, "quotes": {},
        }
        for user_side in ("buy", "sell") if side == "both" else (side,):
            maker_side = maker_sides[user_side]
            rows = data.get(maker_side)
            if not isinstance(rows, list):
                raise C2CError(f"C2C 返回格式异常：{maker_side} 应为列表")
            quotes = []
            for row in rows:
                if not isinstance(row, dict):
                    raise C2CError("C2C 返回格式异常：报价应为对象")
                try:
                    price, available, minimum, maximum = (
                        Decimal(str(row[key])) for key in (
                            "price", "availableAmount", "quoteMinAmountPerOrder", "quoteMaxAmountPerOrder"
                        )
                    )
                except (KeyError, InvalidOperation, ValueError):
                    raise C2CError("C2C 返回格式异常：报价金额字段无效") from None
                if (not all(value.is_finite() for value in (price, available, minimum, maximum))
                        or price <= 0 or available < 0 or minimum < 0 or maximum < minimum):
                    raise C2CError("C2C 返回格式异常：报价金额范围无效")
                methods = row.get("paymentMethods")
                if not isinstance(methods, list) or not all(isinstance(item, str) for item in methods):
                    raise C2CError("C2C 返回格式异常：paymentMethods 应为字符串列表")
                if (row.get("side") != maker_side or str(row.get("baseCurrency", "")).lower() != base.lower()
                        or str(row.get("quoteCurrency", "")).lower() != quote.lower()):
                    raise C2CError("C2C 返回的币种或挂单方向与请求不符")
                if available == 0 or (payments and not set(payments).intersection(methods)):
                    continue
                if amount is not None and not (minimum <= amount <= maximum and available * price >= amount):
                    continue
                quotes.append({
                    "ad_id": str(row.get("id", "")), "side": user_side, "merchant_side": maker_side,
                    "merchant": row.get("nickName", ""), "price": str(price), "available_amount": str(available),
                    "min_amount": str(minimum), "max_amount": str(maximum), "payment_methods": methods,
                    "completed_rate": row.get("completedRate"),
                    "completed_orders": row.get("completedOrderQuantity"),
                })
            quotes.sort(key=lambda item: Decimal(item["price"]), reverse=user_side == "sell")
            snapshot["matched_counts"][user_side] = len(quotes)
            snapshot["quotes"][user_side] = quotes[:limit]
        return snapshot
