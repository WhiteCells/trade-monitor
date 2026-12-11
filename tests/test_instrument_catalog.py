
from trade.application.services.instrument_catalog import InstrumentCatalog
from trade.infrastructure.okx_client import OkxApiError


def _row(inst_id: str, *, state: str = "live") -> dict:
    return {"instId": inst_id, "state": state, "ctValCcy": inst_id.split("-")[0]}


class FakeClient:
    def __init__(self, rows=None, *, fail: bool = False):
        self.rows = rows if rows is not None else [
            _row("BTC-USDT-SWAP"), _row("SOL-USDT-SWAP"), _row("DOGE-USDT-SWAP"),
            _row("ETH-USDT-SWAP"), _row("SOL-USDC-SWAP"), _row("OLD-USDT-SWAP", state="suspend"),
        ]
        self.fail = fail
        self.calls = 0

    def instruments(self, inst_type: str = "SWAP"):
        self.calls += 1
        if self.fail:
            raise OkxApiError("boom")
        return list(self.rows)


def test_only_live_usdt_swaps_are_listed():
    rows = InstrumentCatalog(FakeClient()).search(limit=50)
    ids = [row["inst_id"] for row in rows]
    assert ids == ["BTC-USDT-SWAP", "DOGE-USDT-SWAP", "ETH-USDT-SWAP", "SOL-USDT-SWAP"]
    assert all(row["quote_ccy"] == "USDT" for row in rows)


def test_search_matches_coin_and_ranks_the_exact_base_first():
    rows = InstrumentCatalog(FakeClient()).search("SOL")
    assert [row["inst_id"] for row in rows] == ["SOL-USDT-SWAP"]


def test_search_accepts_a_partial_instrument_id():
    rows = InstrumentCatalog(FakeClient()).search("doge-usd")
    assert [row["inst_id"] for row in rows] == ["DOGE-USDT-SWAP"]


def test_empty_query_returns_the_whole_catalog():
    assert len(InstrumentCatalog(FakeClient()).search(None, limit=50)) == 4


def test_catalog_is_cached_between_queries():
    client = FakeClient()
    catalog = InstrumentCatalog(client)
    catalog.search("BTC")
    catalog.search("ETH")
    assert client.calls == 1


def test_failure_keeps_the_previous_catalog():
    client = FakeClient()
    catalog = InstrumentCatalog(client)
    assert catalog.search("BTC")
    client.fail = True
    catalog._loaded_at = 0.0          # force a refetch that fails
    assert [row["inst_id"] for row in catalog.search("BTC")] == ["BTC-USDT-SWAP"]
