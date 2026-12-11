import json
import tempfile
import unittest
from pathlib import Path

from trade.application.services.collector import MarketCollector
from trade.infrastructure.config import AppConfig, DataConfig, MarketConfig


class FakeClient:
    def __init__(self):
        self.trade_batch = [
            {"trade_id": "1", "price": 100.0, "size": 2.0, "side": "buy", "timestamp": 1000},
            {"trade_id": "2", "price": 101.0, "size": 1.0, "side": "sell", "timestamp": 2000},
        ]

    def candles(self, inst_id, bar, limit):
        return [{
            "ts": index * 60_000, "open": 100.0 + index, "high": 101.0 + index,
            "low": 99.0 + index, "close": 100.0 + index, "volume": 10.0,
            "volume_currency": 1.0, "volume_quote": 100.0 + index, "confirm": 1,
        } for index in range(40)]

    def order_book(self, inst_id, size):
        return {"asks": [], "bids": []}

    def recent_trades(self, inst_id):
        return sorted(self.trade_batch, key=lambda trade: trade["timestamp"])

    def open_interest(self, inst_id):
        return {"instId": inst_id, "oi": "123"}

    def funding_rate(self, inst_id):
        return {"fundingRate": "0.0001"}

    def mark_price(self, inst_id):
        return {"markPx": "101"}

    def index_ticker(self, inst_id):
        return {"idxPx": "100"}

    def liquidation_orders(self, inst_id):
        return [{"details": []}]


class CollectorTests(unittest.TestCase):
    def test_collect_writes_analytics_and_deduplicates_trade_flow(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = AppConfig(
                market=MarketConfig(instruments=("ZEC-USDT-SWAP",), bars=("1m",)),
                data=DataConfig(root=root),
            )
            client = FakeClient()
            collector = MarketCollector(client, config)
            first = collector.collect_once()
            self.assertEqual(first["market_data"]["basis"]["basis"], 1.0)
            self.assertTrue((root / "indicators" / "atr" / "1m" / "ZEC-USDT-SWAP.jsonl").exists())
            self.assertTrue((root / "derivatives" / "open_interest" / "ZEC-USDT-SWAP.jsonl").exists())
            self.assertTrue((root / "derivatives" / "basis" / "ZEC-USDT-SWAP.jsonl").exists())

            client.trade_batch.append(
                {"trade_id": "3", "price": 102.0, "size": 4.0, "side": "buy", "timestamp": 3000}
            )
            collector._last_analytics_at = 0.0
            second = collector.collect_once()
            flow = second["market_data"]["trade_flow"]
            self.assertEqual(flow["new_trade_count"], 1)
            self.assertEqual(flow["new_buy_volume"], 4.0)
            self.assertEqual(flow["cvd_cumulative"], 5.0)
            raw_files = list((root / "order_flow" / "trades").glob("*.jsonl"))
            self.assertEqual(len(raw_files), 1)
            persisted_batches = [json.loads(line) for line in raw_files[0].read_text().splitlines()]
            self.assertEqual(sum(len(row["data"]) for row in persisted_batches), 3)

            restarted = MarketCollector(client, config)
            resumed = restarted.collect_once()["market_data"]["trade_flow"]
            self.assertEqual(resumed["new_trade_count"], 0)
            self.assertEqual(resumed["cvd_cumulative"], 5.0)


class FlakyClient(FakeClient):
    def __init__(self):
        super().__init__()
        self.failures = 0

    def recent_trades(self, inst_id):
        if self.failures <= 0:
            self.failures += 1
            raise RuntimeError("temporary outage")
        return super().recent_trades(inst_id)


class CollectorStorageTests(unittest.TestCase):
    def test_candles_are_stored_once_per_closed_bar(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = AppConfig(
                market=MarketConfig(instruments=("ZEC-USDT-SWAP",), bars=("1m",)),
                data=DataConfig(root=root),
            )
            collector = MarketCollector(FakeClient(), config)
            collector.collect_once()
            path = root / "klines" / "1m_ZEC-USDT-SWAP.jsonl"
            lines = path.read_text().splitlines()
            self.assertEqual(len(lines), 40)
            first_size = path.stat().st_size
            collector.collect_once()
            self.assertEqual(path.stat().st_size, first_size)
            self.assertTrue((root / "klines" / "live" / "1m_ZEC-USDT-SWAP.json").exists())
            self.assertLess(path.stat().st_size, 40 * 200)

    def test_optional_endpoint_failure_does_not_stop_the_round(self):
        with tempfile.TemporaryDirectory() as directory:
            config = AppConfig(
                market=MarketConfig(instruments=("ZEC-USDT-SWAP",), bars=("1m",)),
                data=DataConfig(root=Path(directory)),
            )
            from trade.infrastructure.okx_client import OkxApiError

            class BrokenClient(FakeClient):
                def open_interest(self, inst_id):
                    raise OkxApiError("oi unavailable", retryable=True)

            result = MarketCollector(BrokenClient(), config).collect_once()
            self.assertIn("1m", result)
            self.assertNotIn("open_interest", result["market_data"])
            errors = list((Path(directory) / "collection_errors").glob("*.jsonl"))
            self.assertTrue(errors)

    def test_run_forever_survives_an_unexpected_error(self):
        with tempfile.TemporaryDirectory() as directory:
            config = AppConfig(
                market=MarketConfig(instruments=("ZEC-USDT-SWAP",), bars=("1m",)),
                data=DataConfig(root=Path(directory), interval_seconds=0.01),
            )
            client = FlakyClient()
            calls = {"sleep": 0}

            def sleep(_seconds):
                calls["sleep"] += 1
                if calls["sleep"] >= 3:
                    raise KeyboardInterrupt

            collector = MarketCollector(client, config, sleep=sleep)
            with self.assertRaises(KeyboardInterrupt):
                collector.run_forever()
            self.assertEqual(client.failures, 1)
            self.assertGreaterEqual(calls["sleep"], 3)


if __name__ == "__main__":
    unittest.main()