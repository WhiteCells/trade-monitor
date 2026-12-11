import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from trade.application.services.data_health import inspect_instrument, read_candles


def candle(ts, close=100.0):
    return {"ts": ts, "open": 100.0, "high": 101.0, "low": 99.0, "close": close,
            "volume": 1.0, "volume_currency": 1.0, "volume_quote": 100.0, "confirm": 1}


class ReadTests(unittest.TestCase):
    def test_reads_both_layouts(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "1m_X.jsonl"
            path.write_text(json.dumps(candle(0)) + "\n" +
                            json.dumps({"time": "t", "data": [candle(60_000)]}) + "\n")
            rows, stats = read_candles(path)
            self.assertEqual([row["ts"] for row in rows], [0, 60_000])
            self.assertEqual(stats["snapshot_lines"], 1)


class InspectTests(unittest.TestCase):
    def test_reports_gap_and_staleness(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "klines" / "live").mkdir(parents=True)
            now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
            base = int(now.timestamp() * 1000) - 20 * 60_000
            rows = [candle(base + index * 60_000) for index in range(10)]
            rows = rows[:5] + rows[6:]  # drop one candle
            path = root / "klines" / "1m_X.jsonl"
            path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
            (root / "klines" / "live" / "1m_X.json").write_text(json.dumps(
                {"time": (now - timedelta(seconds=5)).isoformat().replace("+00:00", "Z"),
                 "data": [candle(base + 10 * 60_000)]}))
            report = inspect_instrument(root, "X", ["1m"], now=now)
            bar = report["bars"]["1m"]
            self.assertEqual(bar["gaps"], 1)
            self.assertTrue(bar["compact"])
            self.assertEqual(bar["live_snapshot_rows"], 1)
            self.assertFalse(report["healthy"])
            self.assertTrue(any("缺口" in issue for issue in bar["issues"]))

    def test_legacy_file_is_flagged(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "klines").mkdir(parents=True)
            path = root / "klines" / "1m_X.jsonl"
            path.write_text(json.dumps({"time": "t", "data": [candle(0)]}) + "\n")
            report = inspect_instrument(root, "X", ["1m"])
            self.assertFalse(report["bars"]["1m"]["compact"])

    def test_missing_file_is_not_healthy(self):
        with tempfile.TemporaryDirectory() as directory:
            report = inspect_instrument(directory, "X", ["1m"])
            self.assertFalse(report["healthy"])
            self.assertEqual(report["bars"]["1m"]["candles"], 0)


if __name__ == "__main__":
    unittest.main()
