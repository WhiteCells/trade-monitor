import datetime
import json
import tempfile
import time
import unittest
from pathlib import Path

from trade.application.services.features import (
    FeatureCollector,
    feature_snapshot,
    group_yearly,
    multi_levels,
    period_extremes,
    swing_levels,
)
from trade.infrastructure.okx_client import OkxApiError


def make_candles(count=120, start=100.0, step=60_000):
    rows = []
    for index in range(count):
        base = start + index * 0.2 + (3 if index % 10 < 5 else -3)
        rows.append({
            "ts": index * step,
            "open": base, "high": base + 2, "low": base - 2, "close": base + 0.5,
            "volume": 10 + index % 7, "volume_currency": 1.0, "volume_quote": 100.0,
            "confirm": 1,
        })
    return rows


class FakeClient:
    def __init__(self, candles=None):
        self.rows = candles or make_candles()
        self.calls = []

    def candles(self, inst_id, bar, limit):
        self.calls.append(("candles", inst_id, bar))
        return list(self.rows)

    def funding_rate(self, inst_id):
        self.calls.append(("funding", inst_id))
        return {"fundingRate": "0.0001", "fundingTime": "1795000000000"}

    def request(self, method, path, *, params=None, payload=None, authenticated=False):
        self.calls.append(("request", path))
        if "long-short" in path:
            return {"data": [["1795000000000", "1.23"]]}
        return {"data": []}


class YearlyTests(unittest.TestCase):
    def test_groups_only_complete_years(self):
        rows = []
        for year in (2024, 2025):
            for month in range(12):
                ts = int(datetime.datetime(year, month + 1, 1, tzinfo=datetime.UTC).timestamp() * 1000)
                rows.append({"ts": ts, "open": 100, "high": 110, "low": 90, "close": 105,
                             "volume": 10, "volume_currency": 1.0, "volume_quote": 100.0, "confirm": 1})
        rows.append({"ts": int(datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC).timestamp() * 1000),
                     "open": 100, "high": 120, "low": 80, "close": 110, "volume": 10,
                     "volume_currency": 1.0, "volume_quote": 100.0, "confirm": 1})
        years = group_yearly(rows)
        self.assertEqual(len(years), 2)
        self.assertEqual(years[0]["high"], 110)
        self.assertEqual(years[-1]["ts"], rows[12]["ts"])


class IndicatorTests(unittest.TestCase):
    def test_period_extremes_covers_window_and_segments(self):
        candles = make_candles()
        extremes = period_extremes(candles)
        self.assertAlmostEqual(extremes["period"]["high"], max(row["high"] for row in candles))
        self.assertAlmostEqual(extremes["period"]["low"], min(row["low"] for row in candles))
        self.assertIn("20", extremes["segments"])
        self.assertIn("120", extremes["segments"])

    def test_swing_levels_split_around_price(self):
        candles = make_candles()
        price = candles[-1]["close"]
        levels = swing_levels(candles, 120)
        self.assertTrue(all(level <= price for level in levels["supports"]))
        self.assertTrue(all(level >= price for level in levels["resistances"]))
        self.assertLessEqual(len(levels["supports"]), 3)

    def test_multi_levels_reports_nearest_support(self):
        levels = multi_levels(make_candles())
        self.assertIn("by_lookback", levels)
        self.assertIsNotNone(levels["nearest_support"])
        self.assertIsNotNone(levels["distance_to_support_pct"])

    def test_snapshot_contains_requested_fields(self):
        snapshot = feature_snapshot(make_candles(), inst_id="BTC-USDT-SWAP", bar="1m",
                                    funding={"fundingRate": "0.0001", "fundingTime": "1"},
                                    long_short={"ratio": 1.2, "ts": 1})
        for key in ("rsi", "macd", "volume", "period_high", "period_low", "segments",
                    "levels", "funding_rate", "long_short_ratio"):
            self.assertIn(key, snapshot)
        self.assertIsNotNone(snapshot["rsi"])
        self.assertIsNotNone(snapshot["macd"]["histogram"])
        self.assertEqual(snapshot["funding_rate"], "0.0001")
        self.assertEqual(snapshot["long_short_ratio"], 1.2)


class CollectorTests(unittest.TestCase):
    def test_writes_klines_and_features_once_per_closed_bar(self):
        with tempfile.TemporaryDirectory() as directory:
            client = FakeClient()
            collector = FeatureCollector(client, directory, ["BTC-USDT-SWAP"], ["1m"],
                                         interval=3, schedule={"1m": 60})
            first = collector.run_once()
            self.assertEqual(first["processed"], 1)
            self.assertEqual(first["written"], len(client.rows))
            feature_file = Path(directory) / "features" / "1m" / "BTC-USDT-SWAP.jsonl"
            self.assertTrue(feature_file.exists())
            record = json.loads(feature_file.read_text().splitlines()[-1])
            self.assertEqual(record["bar"], "1m")
            self.assertIn("levels", record)
            latest = Path(directory) / "features" / "latest" / "1m_BTC-USDT-SWAP.json"
            self.assertTrue(latest.exists())
            # Same closed candle: no duplicate snapshot, no extra fetch inside the schedule.
            calls_before = len(client.calls)
            second = collector.run_once()
            self.assertEqual(second["processed"], 0)
            self.assertEqual(len(client.calls), calls_before)
            self.assertEqual(len(feature_file.read_text().splitlines()), 1)

    def test_respects_max_requests_per_cycle(self):
        with tempfile.TemporaryDirectory() as directory:
            client = FakeClient()
            collector = FeatureCollector(client, directory,
                                         ["A-USDT-SWAP", "B-USDT-SWAP", "C-USDT-SWAP"],
                                         ["1m"], interval=3, max_requests_per_cycle=2)
            result = collector.run_once()
            # Three instruments share one 2-request budget, but each timeframe
            # gets at most budget/len(bars) = 2 requests: the 1m bar takes them.
            self.assertEqual(result["processed"], 2)
            self.assertGreaterEqual(result["due"], 3)

    def test_new_closed_candle_adds_a_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            client = FakeClient()
            collector = FeatureCollector(client, directory, ["BTC-USDT-SWAP"], ["1m"],
                                         interval=1)
            collector.run_once()
            client.rows = make_candles() + [{
                "ts": len(client.rows) * 60_000, "open": 140, "high": 145, "low": 139,
                "close": 144, "volume": 20, "volume_currency": 1.0,
                "volume_quote": 100.0, "confirm": 1}]
            # The key must be eligible again: the loop tick is 1s and the poll
            # interval for 1m is clamped to that same second.
            collector._last_fetch[("BTC-USDT-SWAP", "1m")] = 0.0
            collector.run_once()
            lines = (Path(directory) / "features" / "1m" / "BTC-USDT-SWAP.jsonl").read_text().splitlines()
            self.assertEqual(len(lines), 2)

    def test_status_reports_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            collector = FeatureCollector(FakeClient(), directory, ["BTC-USDT-SWAP"],
                                         ["1m", "1H"], interval=3)
            status = collector.status()
            self.assertEqual(status["instruments"], 1)
            self.assertEqual(status["bar_count"], 2)
            self.assertEqual(status["interval_seconds"], 3)


class RetryClient(FakeClient):
    """Fails a configurable number of times before succeeding."""

    def __init__(self, failures: int, *, retryable: bool = True):
        super().__init__()
        self.remaining = failures
        self.retryable = retryable

    def candles(self, inst_id, bar, limit):
        if self.remaining > 0:
            self.remaining -= 1
            error = OkxApiError("temporary network error", retryable=self.retryable)
            raise error
        return super().candles(inst_id, bar, limit)


class RetryTests(unittest.TestCase):
    def test_transient_failure_is_retried_within_the_cycle(self):
        with tempfile.TemporaryDirectory() as directory:
            client = RetryClient(failures=1)
            sleeps: list[float] = []
            collector = FeatureCollector(client, directory, ["BTC-USDT-SWAP"], ["1m"],
                                         interval=3, max_retries=2, sleep=sleeps.append)
            result = collector.run_once()
            self.assertEqual(result["processed"], 1)
            self.assertEqual(result["errors"], [])
            self.assertEqual(sleeps, [collector.retry_backoff])

    def test_non_retryable_error_fails_fast(self):
        with tempfile.TemporaryDirectory() as directory:
            client = RetryClient(failures=1, retryable=False)
            sleeps: list[float] = []
            collector = FeatureCollector(client, directory, ["BTC-USDT-SWAP"], ["1m"],
                                         interval=3, max_retries=3, sleep=sleeps.append)
            result = collector.run_once()
            self.assertEqual(result["processed"], 0)
            self.assertEqual(len(result["errors"]), 1)
            self.assertEqual(sleeps, [])
            self.assertEqual(collector.consecutive_failures, 1)

    def test_live_bar_outranks_slow_timeframes(self):
        with tempfile.TemporaryDirectory() as directory:
            collector = FeatureCollector(FakeClient(), directory, ["A-USDT-SWAP"], ["1Y", "1m"],
                                         interval=3, max_requests_per_cycle=1, sleep=lambda s: None)
            # 1Y is first in the configured order, but the live 1m feed wins.
            result = collector.run_once()
            self.assertEqual(result["processed"], 1)
            self.assertEqual(collector.client.calls[0], ("candles", "A-USDT-SWAP", "1m"))

    def test_unfetched_instrument_outranks_repeated_live_bar(self):
        with tempfile.TemporaryDirectory() as directory:
            client = FakeClient()
            collector = FeatureCollector(
                client, directory,
                ["A-USDT-SWAP", "B-USDT-SWAP"], ["1m"],
                interval=3, max_requests_per_cycle=1, sleep=lambda s: None,
            )
            collector.run_once()
            # The first instrument is due again before the next cycle starts.
            collector._last_fetch[("A-USDT-SWAP", "1m")] -= 10
            collector.run_once()
            candle_calls = [call for call in client.calls if call[0] == "candles"]
            self.assertEqual(candle_calls[:2], [
                ("candles", "A-USDT-SWAP", "1m"),
                ("candles", "B-USDT-SWAP", "1m"),
            ])


class SlowClient(FakeClient):
    """Adds proxy-like latency so parallel fetching becomes measurable."""

    def __init__(self, latency: float = 0.35):
        super().__init__()
        self.latency = latency

    def candles(self, inst_id, bar, limit):
        time.sleep(self.latency)
        return super().candles(inst_id, bar, limit)


class ParallelCycleTests(unittest.TestCase):
    def test_one_second_interval_keeps_up_with_three_instruments(self):
        """A 1s interval is only honest if a cycle fits inside it."""
        with tempfile.TemporaryDirectory() as directory:
            collector = FeatureCollector(
                SlowClient(), directory,
                ["A-USDT-SWAP", "B-USDT-SWAP", "C-USDT-SWAP"], ["1m"],
                interval=1, sleep=lambda seconds: None,
            )
            started = time.monotonic()
            result = collector.run_once()
            elapsed = time.monotonic() - started
            self.assertEqual(result["processed"], 3)
            # Sequential fetches would need 3 x 0.35s; one parallel wave needs 0.35s.
            self.assertLess(elapsed, 0.9, f"cycle took {elapsed:.2f}s")

    def test_cycle_stops_at_the_interval_budget(self):
        """Slow requests must not stretch a cycle past the loop interval."""
        with tempfile.TemporaryDirectory() as directory:
            collector = FeatureCollector(
                SlowClient(latency=0.6), directory,
                ["A-USDT-SWAP", "B-USDT-SWAP", "C-USDT-SWAP"], ["1m"],
                interval=1, max_parallel=1, sleep=lambda seconds: None,
            )
            result = collector.run_once()
            self.assertLess(result["processed"], 3)


class DueScheduleTests(unittest.TestCase):
    def test_each_timeframe_follows_its_own_interval(self):
        """1m every second, 1D once a day — not "everything on every tick"."""
        with tempfile.TemporaryDirectory() as directory:
            collector = FeatureCollector(FakeClient(), directory, ["A-USDT-SWAP"],
                                         ["1m", "1D"], interval=1, sleep=lambda s: None)
            now = time.monotonic()
            collector._last_fetch[("A-USDT-SWAP", "1m")] = now - 1.1
            collector._last_fetch[("A-USDT-SWAP", "1D")] = now - 100.0
            self.assertTrue(collector._due(("A-USDT-SWAP", "1m"), now))
            self.assertFalse(collector._due(("A-USDT-SWAP", "1D"), now))

    def test_next_due_in_reports_the_soonest_key(self):
        with tempfile.TemporaryDirectory() as directory:
            collector = FeatureCollector(FakeClient(), directory, ["A-USDT-SWAP"],
                                         ["1m", "1D"], interval=1, sleep=lambda s: None)
            now = time.monotonic()
            collector._last_fetch[("A-USDT-SWAP", "1m")] = now - 0.5
            collector._last_fetch[("A-USDT-SWAP", "1D")] = now - 100.0
            wait = collector.next_due_in()
            self.assertGreater(wait, 0.0)
            self.assertLessEqual(wait, 0.51)

    def test_unfetched_key_is_due_immediately(self):
        with tempfile.TemporaryDirectory() as directory:
            collector = FeatureCollector(FakeClient(), directory, ["A-USDT-SWAP"],
                                         ["1m"], interval=1, sleep=lambda s: None)
            self.assertEqual(collector.next_due_in(), 0.0)


class LiveRefreshTests(unittest.TestCase):
    def test_live_bar_snapshot_refreshes_while_candle_is_forming(self):
        with tempfile.TemporaryDirectory() as directory:
            clock = {"now": 0.0}

            def fake_sleep(seconds):
                clock["now"] += seconds

            client = FakeClient()
            collector = FeatureCollector(client, directory, ["BTC-USDT-SWAP"], ["1m"],
                                         interval=3, schedule={"1m": 3}, sleep=fake_sleep)
            collector._last_fetch[("BTC-USDT-SWAP", "1m")] = 0.0
            collector.run_once()
            first = json.loads((Path(directory) / "features" / "latest" / "1m_BTC-USDT-SWAP.json").read_text())["time"]
            # Advance past the live refresh window without a new closed candle.
            clock["now"] = 10.0
            collector._last_fetch[("BTC-USDT-SWAP", "1m")] = 0.0
            collector.live_refresh_seconds = 0.0
            collector.run_once()
            second = json.loads((Path(directory) / "features" / "latest" / "1m_BTC-USDT-SWAP.json").read_text())["time"]
            self.assertNotEqual(first, second)
            # Klines remain append-only: the same candle is not duplicated.
            lines = (Path(directory) / "klines" / "1m_BTC-USDT-SWAP.jsonl").read_text().splitlines()
            self.assertEqual(len(lines), len(client.rows))


class RoundRobinTests(unittest.TestCase):
    def _collector(self, directory, **kwargs):
        return FeatureCollector(FakeClient(), directory, ["A-USDT-SWAP", "B-USDT-SWAP"],
                                ["1m", "1D"], sleep=lambda s: None, **kwargs)

    def test_poll_interval_is_the_operator_setting(self):
        with tempfile.TemporaryDirectory() as directory:
            collector = self._collector(directory, interval=30)
            self.assertEqual(collector.poll_interval("1m"), 30)
            self.assertEqual(collector.poll_interval("1D"), 1440)
            self.assertEqual(collector.loop_tick, 1.0)

    def test_fast_loop_fetches_at_the_configured_interval(self):
        with tempfile.TemporaryDirectory() as directory:
            collector = self._collector(directory, interval=30)
            key = ("A-USDT-SWAP", "1m")
            collector._last_fetch[key] = 100.0
            # Due flag: 1 means "not yet due" (0 would be due).
            self.assertEqual(collector._priority(key, 120.0, 0)[0], 1)
            self.assertEqual(collector._priority(key, 131.0, 0)[0], 0)

    def test_slow_timeframe_is_not_fetched_with_every_cycle(self):
        with tempfile.TemporaryDirectory() as directory:
            collector = self._collector(directory, interval=3, max_requests_per_cycle=2)
            collector.run_once()
            collector._last_fetch[("A-USDT-SWAP", "1D")] = 100.0
            collector._last_fetch[("B-USDT-SWAP", "1D")] = 100.0
            # A 1D key is not collected again until its 1440s interval passes.
            # 1D interval is 1440s: at +100s it is not due, at +1500s it is.
            self.assertEqual(collector._priority(("A-USDT-SWAP", "1D"), 200.0, 0)[0], 1)
            self.assertEqual(collector._priority(("A-USDT-SWAP", "1D"), 1600.0, 0)[0], 0)
            self.assertGreaterEqual(collector.poll_interval("1D"), 1440)


class FairSchedulingTests(unittest.TestCase):
    def test_slow_timeframe_gets_its_turn_among_fast_ones(self):
        with tempfile.TemporaryDirectory() as directory:
            collector = FeatureCollector(
                FakeClient(), directory,
                ["A-USDT-SWAP", "B-USDT-SWAP", "C-USDT-SWAP"],
                ["1m", "1H"], interval=3, sleep=lambda s: None,
            )
            now = 1_000.0
            # 1m was refreshed 2 seconds ago (3s interval, not due yet) while the
            # 1H key waited 30 seconds of its 60s interval.
            for inst in ("A-USDT-SWAP", "B-USDT-SWAP", "C-USDT-SWAP"):
                collector._last_fetch[(inst, "1m")] = now - 2.0
            collector._last_fetch[("A-USDT-SWAP", "1H")] = now - 30.0
            fast = collector._priority(("B-USDT-SWAP", "1m"), now, 0)
            slow = collector._priority(("A-USDT-SWAP", "1H"), now, 1)
            # Neither is due yet; the larger relative wait goes first
            # (1m has waited 0.67 intervals, 1H only 0.5).
            self.assertEqual(fast[0], 1)
            self.assertEqual(slow[0], 1)
            self.assertLess(fast[1], slow[1])

    def test_fair_share_sums_to_one(self):
        with tempfile.TemporaryDirectory() as directory:
            collector = FeatureCollector(FakeClient(), directory, ["A-USDT-SWAP"],
                                         ["1m", "5m", "1H"], interval=3)
            total = sum(collector.fair_share(bar) for bar in collector.bars)
            self.assertAlmostEqual(total, 1.0)
            self.assertGreater(collector.fair_share("1m"), collector.fair_share("1H"))


if __name__ == "__main__":
    unittest.main()
