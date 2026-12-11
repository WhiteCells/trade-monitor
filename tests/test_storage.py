import json
import tempfile
import unittest
from pathlib import Path

from trade.infrastructure.storage import JsonlStore, compact_kline_file, valid_candle


def candle(ts, close=100.0, confirm=1):
    return {"ts": ts, "open": 100.0, "high": 101.0, "low": 99.0, "close": close,
            "volume": 1.0, "volume_currency": 1.0, "volume_quote": 100.0, "confirm": confirm}


class CandleValidationTests(unittest.TestCase):
    def test_rejects_broken_ohlc(self):
        self.assertIsNone(valid_candle({**candle(0), "high": 98.0}))
        self.assertIsNone(valid_candle({**candle(0), "low": 0}))
        self.assertIsNone(valid_candle({**candle(0), "volume": -1}))
        self.assertIsNone(valid_candle("not a dict"))

    def test_marks_unconfirmed(self):
        self.assertEqual(valid_candle(candle(0, confirm=0))["confirm"], 0)


class AppendCandleTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def test_only_new_confirmed_candles_are_appended(self):
        store = JsonlStore(self.root)
        rows = [candle(0), candle(60_000), candle(120_000, confirm=0)]
        added = store.append_candles("1m", "X", rows)
        self.assertEqual([row["ts"] for row in added], [0, 60_000])
        again = store.append_candles("1m", "X", rows)
        self.assertEqual(again, [])
        added = store.append_candles("1m", "X", [candle(180_000)])
        self.assertEqual([row["ts"] for row in added], [180_000])
        lines = store.kline_path("1m", "X").read_text().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertEqual(json.loads(lines[-1])["ts"], 180_000)

    def test_restart_resumes_without_duplicates(self):
        rows = [candle(0), candle(60_000)]
        JsonlStore(self.root).append_candles("1m", "X", rows)
        restarted = JsonlStore(self.root)
        self.assertEqual(restarted.last_candle_ts("1m", "X"), 60_000)
        self.assertEqual(restarted.append_candles("1m", "X", rows), [])
        self.assertEqual(restarted.append_candles("1m", "X", [candle(120_000)]),
                         [candle(120_000)])

    def test_live_snapshot_is_atomic_and_complete(self):
        store = JsonlStore(self.root)
        path = store.write_live_candles("1m", "X", [candle(60_000), candle(0)], "2026-01-01T00:00:00Z")
        payload = json.loads(path.read_text())
        self.assertEqual(payload["time"], "2026-01-01T00:00:00Z")
        self.assertEqual([row["ts"] for row in payload["data"]], [0, 60_000])

    def test_scan_handles_legacy_snapshot_file(self):
        path = self.root / "klines" / "1m_X.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"time": "t", "data": [candle(0), candle(60_000)]}) + "\n")
        self.assertEqual(JsonlStore(self.root).last_candle_ts("1m", "X"), 60_000)
        JsonlStore(self.root).append_candles("1m", "X", [candle(120_000)])
        self.assertEqual(len(path.read_text().splitlines()), 2)


class CompactTests(unittest.TestCase):
    def test_legacy_file_is_reduced_to_unique_candles(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "1m_X.jsonl"
            lines = [
                {"time": "a", "data": [candle(0), candle(60_000)]},
                {"time": "b", "data": [candle(60_000, close=101.0), candle(120_000)]},
                {"time": "c", "data": [candle(120_000, confirm=0)]},
            ]
            path.write_text("\n".join(json.dumps(line) for line in lines) + "\n")
            result = compact_kline_file(path)
            # The unconfirmed row is dropped, but the confirmed row for the same
            # timestamp from the previous snapshot survives.
            self.assertEqual(result["kept_candles"], 3)
            self.assertEqual(result["snapshot_lines"], 3)
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual([row["ts"] for row in rows], [0, 60_000, 120_000])
            self.assertEqual(rows[1]["close"], 101.0)
            self.assertLess(result["after_bytes"], result["before_bytes"])

    def test_dry_run_does_not_touch_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "1m_X.jsonl"
            original = json.dumps({"time": "a", "data": [candle(0)]}) + "\n"
            path.write_text(original)
            compact_kline_file(path, dry_run=True)
            self.assertEqual(path.read_text(), original)


class StateTests(unittest.TestCase):
    def test_state_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            store = JsonlStore(directory)
            store.save_state("portfolio", "portfolio", {"positions": {"X": {"size": 1}}})
            self.assertEqual(store.load_state("portfolio", "portfolio")["positions"]["X"]["size"], 1)
            self.assertEqual(store.load_state("portfolio", "missing"), {})


if __name__ == "__main__":
    unittest.main()
