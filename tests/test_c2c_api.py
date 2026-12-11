"""C2C quotes: caching, buy/sell split and the HTTP surface."""


from fastapi.testclient import TestClient

from trade.application.services.c2c_service import C2CService
from trade.infrastructure.c2c import C2CError
from trade.infrastructure.config import AppConfig
from trade.interfaces.api.app import create_app


def _quote(side: str, price: str, merchant: str = "m") -> dict:
    return {
        "ad_id": f"{side}-1", "side": side, "merchant_side": "sell" if side == "buy" else "buy",
        "merchant": merchant, "price": price, "available_amount": "1000",
        "min_amount": "100", "max_amount": "5000", "payment_methods": ["aliPay"],
        "completed_rate": "0.98", "completed_orders": 12,
    }


class FakeClient:
    def __init__(self, *, fail: bool = False):
        self.calls = 0
        self.fail = fail

    def snapshot(self, **kwargs):
        self.calls += 1
        if self.fail:
            raise C2CError("boom")
        return {
            "collected_at": "2026-12-11T00:00:00Z", "base_currency": "USDT",
            "quote_currency": "CNY", "amount": None, "payment_methods": [],
            "matched_counts": {"buy": 1, "sell": 1},
            "quotes": {"buy": [_quote("buy", "7.25")], "sell": [_quote("sell", "7.31")]},
        }


def _config(tmp_path):
    return AppConfig.from_mapping({"data": {"root": str(tmp_path / "data")},
                                   "logs": {"root": str(tmp_path / "logs")}})


def test_snapshot_is_cached_between_polls(tmp_path):
    client = FakeClient()
    service = C2CService(_config(tmp_path).okx, client=client, cache_seconds=5.0)
    first = service.snapshot()
    second = service.snapshot()
    assert client.calls == 1
    assert first["quotes"]["buy"][0]["price"] == "7.25"
    assert second["quotes"]["sell"][0]["price"] == "7.31"
    assert "_key" not in second


def test_cache_expires(tmp_path):
    clock = {"now": 0.0}
    client = FakeClient()
    service = C2CService(_config(tmp_path).okx, client=client, cache_seconds=5.0,
                         clock=lambda: clock["now"])
    service.snapshot()
    clock["now"] = 6.0
    service.snapshot()
    assert client.calls == 2


def test_endpoint_returns_both_sides(tmp_path):
    app = create_app(_config(tmp_path), c2c=C2CService(_config(tmp_path).okx, client=FakeClient()))
    with TestClient(app) as client:
        response = client.get("/api/v1/c2c/quotes")
    assert response.status_code == 200
    payload = response.json()
    assert payload["quotes"]["buy"][0]["merchant_side"] == "sell"
    assert payload["quotes"]["sell"][0]["price"] == "7.31"


def test_endpoint_reports_exchange_failures(tmp_path):
    app = create_app(_config(tmp_path), c2c=C2CService(_config(tmp_path).okx, client=FakeClient(fail=True)))
    with TestClient(app) as client:
        response = client.get("/api/v1/c2c/quotes")
    assert response.status_code == 502
    assert "C2C" in response.json()["detail"]


def test_filters_are_forwarded_to_the_client(tmp_path):
    from decimal import Decimal

    class RecordingClient(FakeClient):
        def __init__(self):
            super().__init__()
            self.seen = None

        def snapshot(self, **kwargs):
            self.seen = kwargs
            return super().snapshot(**kwargs)

    client = RecordingClient()
    service = C2CService(_config(tmp_path).okx, client=client)
    service.snapshot(payment="aliPay", amount=Decimal("1000"), limit=5)
    assert client.seen["payments"] == ("aliPay",)
    assert client.seen["amount"] == Decimal("1000")
    assert client.seen["limit"] == 5


def test_endpoint_accepts_amount_and_payment(tmp_path):
    app = create_app(_config(tmp_path), c2c=C2CService(_config(tmp_path).okx, client=FakeClient()))
    with TestClient(app) as client:
        ok = client.get("/api/v1/c2c/quotes", params={"amount": "1000", "payment": "aliPay"})
        bad = client.get("/api/v1/c2c/quotes", params={"amount": "-5"})
    assert ok.status_code == 200
    assert bad.status_code == 422
