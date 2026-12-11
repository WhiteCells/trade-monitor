import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from trade.infrastructure.history import HistoryDownloader
from trade.infrastructure.okx_client import OkxApiError
from trade.interfaces.cli.main import build_parser, main

END_MS = 1_800_000_000_000
START_MS = END_MS - 86_400_000


def candle(timestamp: int, close: float) -> list[str]:
    return [
        str(timestamp), str(close), str(close + 1), str(close - 1), str(close),
        "10", "1", "1000", "1",
    ]


class FakeHistoryClient:
    def __init__(self, *, days=1):
        self.requests = []
        self.start = END_MS - days * 86_400_000

    def request(self, method, path, *, params=None):
        params = dict(params or {})
        self.requests.append((path, params))
        if path == "/api/v5/public/instruments":
            return {"data": [{"instId": params["instId"], "ctVal": "1"}]}
        if path == "/api/v5/market/history-candles":
            interval = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1H": 3_600_000, "4H": 14_400_000}[params["bar"]]
            latest = min(END_MS, (int(params["after"]) - 1) // interval * interval)
            return {"data": [candle(ts, 100.0) for ts in range(
                latest, max(self.start - 1, latest - params["limit"] * interval), -interval,
            )]}
        if path == "/api/v5/market/history-trades":
            if params.get("type") == "2":
                return {"data": [
                    {"instId": "ZEC-USDT-SWAP", "tradeId": "13", "px": "101", "sz": "2", "side": "buy", "source": "0", "ts": str(END_MS - 1000)},
                    {"instId": "ZEC-USDT-SWAP", "tradeId": "12", "px": "100", "sz": "1", "side": "sell", "source": "0", "ts": str(END_MS - 2000)},
                    {"instId": "ZEC-USDT-SWAP", "tradeId": "11", "px": "99", "sz": "1", "side": "sell", "source": "0", "ts": str(END_MS - 3000)},
                ]}
            return {"data": [
                {"instId": "ZEC-USDT-SWAP", "tradeId": "10", "px": "99", "sz": "1", "side": "sell", "source": "0", "ts": str(END_MS - 4000)},
                {"instId": "ZEC-USDT-SWAP", "tradeId": "9", "px": "98", "sz": "1", "side": "sell", "source": "0", "ts": str(START_MS - 1)},
            ]}
        if path == "/api/v5/public/funding-rate-history":
            if int(params["after"]) > END_MS:
                return {"data": [
                    {"instId": "ZEC-USDT-SWAP", "fundingTime": str(END_MS - 1000), "fundingRate": "0.0001", "realizedRate": "0.0001", "method": "next", "formulaType": "withRate"},
                    {"instId": "ZEC-USDT-SWAP", "fundingTime": str(END_MS - 2000), "fundingRate": "-0.0002", "realizedRate": "", "method": "next", "formulaType": "withRate"},
                ]}
            return {"data": [
                {"instId": "ZEC-USDT-SWAP", "fundingTime": str(START_MS), "fundingRate": "0.0003", "realizedRate": "0.0003", "method": "next", "formulaType": "withRate"},
            ]}
        raise AssertionError(f"unexpected request: {path} {params}")

    def order_book(self, inst_id, size):
        self.requests.append(("client.order_book", {"inst_id": inst_id, "size": size}))
        return {"seqId": "1", "ts": str(END_MS), "asks": [["101", "2"]], "bids": [["99", "3"]]}


class HistoryDownloaderTests(unittest.TestCase):
    def test_downloads_and_deduplicates_official_history(self):
        client = FakeHistoryClient()
        progress = []
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "history"
            downloader = HistoryDownloader(client, root, page_delay=0)
            manifest = downloader.download(
                "ZEC-USDT-SWAP",
                ("1m",),
                days=1,
                max_trades=10,
                end_ms=END_MS,
                progress=progress.append,
            )

            candles = [json.loads(line) for line in (root / "klines" / "1m_ZEC-USDT-SWAP.jsonl").read_text().splitlines()]
            trades = [json.loads(line) for line in (root / "trades" / "ZEC-USDT-SWAP.jsonl").read_text().splitlines()]
            funding = [json.loads(line) for line in (root / "funding_rates" / "ZEC-USDT-SWAP.jsonl").read_text().splitlines()]
            self.assertEqual(len(candles), 1441)
            self.assertEqual([row["trade_id"] for row in trades], ["10", "11", "12", "13"])
            self.assertEqual([row["funding_time"] for row in funding], [START_MS, END_MS - 2000, END_MS - 1000])
            self.assertTrue((root / "metadata" / "ZEC-USDT-SWAP.json").exists())
            self.assertTrue((root / "order_book" / "ZEC-USDT-SWAP.json").exists())
            self.assertEqual(manifest["errors"], [])
            self.assertEqual(manifest["api_page_requests"], 9)
            self.assertTrue(manifest["files"]["klines/1m_ZEC-USDT-SWAP.jsonl"]["complete"])
            self.assertTrue(any("K 线 1m" in item for item in progress))

            trade_requests = [params for path, params in client.requests if path == "/api/v5/market/history-trades"]
            self.assertEqual(trade_requests[1]["after"], "11")

            second = downloader.download(
                "ZEC-USDT-SWAP",
                ("1m",),
                days=1,
                max_trades=10,
                end_ms=END_MS,
            )
            self.assertEqual(second["files"]["trades/ZEC-USDT-SWAP.jsonl"]["file_records"], 4)
            self.assertEqual(second["api_page_requests"], 4)
            self.assertEqual(second["files"]["klines/1m_ZEC-USDT-SWAP.jsonl"]["downloaded_records"], 0)

    def test_full_year_paginates_and_respects_time_bounds(self):
        client = FakeHistoryClient(days=365)
        with tempfile.TemporaryDirectory() as directory:
            manifest = HistoryDownloader(client, directory, page_delay=0).download(
                "ZEC-USDT-SWAP", ("1H", "4H"), end_ms=END_MS, max_trades=10,
            )
        self.assertEqual(manifest["requested_days"], 365)
        self.assertEqual(manifest["errors"], [])
        for bar, count in (("1H", 8761), ("4H", 2191)):
            summary = manifest["files"][f"klines/{bar}_ZEC-USDT-SWAP.jsonl"]
            self.assertEqual(summary["range_records"], count)
            self.assertEqual(summary["expected_records"], count)
            self.assertEqual(summary["missing_records"], 0)
            self.assertTrue(summary["complete"])
        requests = [params for path, params in client.requests if path.endswith("history-candles")]
        self.assertEqual(requests[0]["after"], str(END_MS + 1))
        self.assertTrue(all(params["limit"] == 300 for params in requests))
        self.assertGreater(len(requests), 30)

    def test_all_configured_periods(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = HistoryDownloader(FakeHistoryClient(), directory, page_delay=0).download(
                "ZEC-USDT-SWAP", ("1m", "5m", "15m", "1H", "4H"), days=1, end_ms=END_MS,
            )
        self.assertEqual(manifest["errors"], [])
        for summary in (v for k, v in manifest["files"].items() if k.startswith("klines/")):
            self.assertTrue(summary["complete"])
            self.assertEqual(summary["range_records"], summary["expected_records"])

    def test_page_limit_keeps_partial_data_and_next_run_resumes(self):
        with tempfile.TemporaryDirectory() as directory:
            first = HistoryDownloader(FakeHistoryClient(), directory, page_delay=0, max_pages=1).download(
                "ZEC-USDT-SWAP", ("1m",), days=1, end_ms=END_MS,
            )
            summary = first["files"]["klines/1m_ZEC-USDT-SWAP.jsonl"]
            self.assertEqual(summary["file_records"], 300)
            self.assertEqual(summary["stop_reason"], "max_pages")
            self.assertFalse(summary["complete"])
            self.assertTrue(any(error["dataset"] == "klines:1m" for error in first["errors"]))
            client = FakeHistoryClient()
            second = HistoryDownloader(client, directory, page_delay=0).download(
                "ZEC-USDT-SWAP", ("1m",), days=1, end_ms=END_MS,
            )
            self.assertEqual(second["errors"], [])
            self.assertEqual(second["files"]["klines/1m_ZEC-USDT-SWAP.jsonl"]["file_records"], 1441)
            first_candle = next(params for path, params in client.requests if path.endswith("history-candles"))
            self.assertEqual(first_candle["after"], str(END_MS - 300 * 60_000 + 1))

    def test_interrupted_download_resumes_from_checkpoint(self):
        client = FakeHistoryClient()
        original = client.request
        pages = 0

        def interrupt(method, path, *, params=None):
            nonlocal pages
            if path.endswith("history-candles"):
                pages += 1
                if pages == 2:
                    raise KeyboardInterrupt
            return original(method, path, params=params)

        client.request = interrupt
        with tempfile.TemporaryDirectory() as directory:
            downloader = HistoryDownloader(client, directory, page_delay=0)
            with self.assertRaises(KeyboardInterrupt):
                downloader.download("ZEC-USDT-SWAP", ("1m",), days=1, end_ms=END_MS)
            checkpoint = Path(directory) / "klines/1m_ZEC-USDT-SWAP.jsonl.partial"
            self.assertEqual(len(checkpoint.read_text().splitlines()), 300)
            client.request = original
            manifest = downloader.download("ZEC-USDT-SWAP", ("1m",), days=1, end_ms=END_MS)
            self.assertEqual(manifest["errors"], [])
            self.assertEqual(manifest["files"]["klines/1m_ZEC-USDT-SWAP.jsonl"]["downloaded_records"], 1141)
            self.assertFalse(checkpoint.exists())

    def test_internal_gap_is_repaired(self):
        with tempfile.TemporaryDirectory() as directory:
            downloader = HistoryDownloader(FakeHistoryClient(), directory, page_delay=0)
            downloader.download("ZEC-USDT-SWAP", ("1m",), days=1, end_ms=END_MS)
            path = Path(directory) / "klines/1m_ZEC-USDT-SWAP.jsonl"
            lines = path.read_text().splitlines()
            path.write_text("\n".join(lines[:500] + lines[501:]) + "\n")
            client = FakeHistoryClient()
            downloader.client = client
            manifest = downloader.download("ZEC-USDT-SWAP", ("1m",), days=1, end_ms=END_MS)
            summary = manifest["files"]["klines/1m_ZEC-USDT-SWAP.jsonl"]
            self.assertTrue(summary["complete"])
            self.assertEqual(summary["downloaded_records"], 1)
            requests = [params for path, params in client.requests if path.endswith("history-candles")]
            self.assertEqual(len(requests), 1)

    def test_transient_failure_retries_the_same_page(self):
        client = FakeHistoryClient()
        original = client.request
        attempted = []

        def fail_once(method, path, *, params=None):
            if path.endswith("history-candles"):
                attempted.append(dict(params))
                if len(attempted) == 1:
                    raise OkxApiError("rate limited", retryable=True)
            return original(method, path, params=params)

        client.request = fail_once
        with tempfile.TemporaryDirectory() as directory, patch("trade.infrastructure.history.time.sleep"):
            manifest = HistoryDownloader(client, directory, page_delay=0).download(
                "ZEC-USDT-SWAP", ("1m",), days=1, end_ms=END_MS,
            )
        self.assertEqual(manifest["errors"], [])
        self.assertEqual(manifest["api_retries"], 1)
        self.assertEqual(attempted[0], attempted[1])

    def test_early_empty_response_is_reported_as_incomplete(self):
        client = FakeHistoryClient()
        original = client.request

        def no_candles(method, path, *, params=None):
            if path.endswith("history-candles"):
                return {"data": []}
            return original(method, path, params=params)

        client.request = no_candles
        with tempfile.TemporaryDirectory() as directory, patch("trade.interfaces.cli.commands.market.OkxClient", return_value=client), patch("builtins.print"):
            exit_code = main([
                "download-history", "--output", directory, "--days", "1", "--bars", "1m",
                "--inst-id", "ZEC-USDT-SWAP", "--end", "2027-01-15T08:00:00Z",
            ])
            manifest = json.loads((Path(directory) / "manifest.json").read_text())
        self.assertEqual(exit_code, 1)
        summary = manifest["files"]["klines/1m_ZEC-USDT-SWAP.jsonl"]
        self.assertFalse(summary["complete"])
        self.assertEqual(summary["missing_records"], 1441)

    def test_cli_defaults_to_one_year_and_parses_end_time(self):
        args = build_parser().parse_args(["download-history", "--end", "2026-11-10T08:00:00+08:00"])
        self.assertEqual(args.days, 365)
        self.assertEqual(args.end, 1794268800000)

    def test_exhausted_retries_preserve_data_for_resume(self):
        client = FakeHistoryClient()
        original = client.request
        attempts = 0

        def fail_after_first_page(method, path, *, params=None):
            nonlocal attempts
            if path.endswith("history-candles"):
                attempts += 1
                if attempts > 1:
                    raise OkxApiError("server unavailable", retryable=True)
            return original(method, path, params=params)

        client.request = fail_after_first_page
        with tempfile.TemporaryDirectory() as directory, patch("trade.infrastructure.history.time.sleep"):
            manifest = HistoryDownloader(client, directory, page_delay=0, max_retries=2).download(
                "ZEC-USDT-SWAP", ("1m",), days=1, end_ms=END_MS,
            )
            summary = manifest["files"]["klines/1m_ZEC-USDT-SWAP.jsonl"]
            self.assertEqual(summary["file_records"], 300)
            self.assertEqual(summary["stop_reason"], "request_error")
            self.assertFalse(summary["complete"])
            self.assertEqual(attempts, 4)
            self.assertEqual(manifest["api_retries"], 2)
            self.assertIn("server unavailable", manifest["errors"][0]["error"])

    def test_repeated_page_is_an_error(self):
        client = FakeHistoryClient()
        original = client.request
        first_page = None

        def repeat_page(method, path, *, params=None):
            nonlocal first_page
            if path.endswith("history-candles"):
                if first_page is None:
                    first_page = original(method, path, params=params)
                return first_page
            return original(method, path, params=params)

        client.request = repeat_page
        with tempfile.TemporaryDirectory() as directory:
            manifest = HistoryDownloader(client, directory, page_delay=0).download(
                "ZEC-USDT-SWAP", ("1m",), days=1, end_ms=END_MS,
            )
        self.assertIn("游标未前进", manifest["errors"][0]["error"])
        self.assertFalse(manifest["files"]["klines/1m_ZEC-USDT-SWAP.jsonl"]["complete"])

    def test_records_after_requested_end_are_excluded(self):
        client = FakeHistoryClient()
        original = client.request

        def with_future_rows(method, path, *, params=None):
            result = original(method, path, params=params)
            if path.endswith("history-candles"):
                result["data"].insert(0, candle(END_MS + 60_000, 102.0))
            elif path.endswith("history-trades"):
                result["data"].insert(0, {"tradeId": "999", "ts": str(END_MS + 1000), "px": "102", "sz": "1", "side": "buy"})
            elif path.endswith("funding-rate-history"):
                result["data"].insert(0, {"fundingTime": str(END_MS + 1000), "fundingRate": "0.1"})
            return result

        client.request = with_future_rows
        with tempfile.TemporaryDirectory() as directory:
            manifest = HistoryDownloader(client, directory, page_delay=0).download(
                "ZEC-USDT-SWAP", ("1m",), days=1, end_ms=END_MS,
            )
            for folder, timestamp_key in (("klines", "ts"), ("trades", "timestamp"), ("funding_rates", "funding_time")):
                for path in (Path(directory) / folder).glob("*.jsonl"):
                    rows = [json.loads(line) for line in path.read_text().splitlines()]
                    self.assertTrue(all(row[timestamp_key] <= END_MS for row in rows))
            self.assertEqual(manifest["errors"], [])

    def test_unclosed_cached_candle_is_refreshed(self):
        with tempfile.TemporaryDirectory() as directory:
            downloader = HistoryDownloader(FakeHistoryClient(), directory, page_delay=0)
            downloader.download("ZEC-USDT-SWAP", ("1m",), days=1, end_ms=END_MS)
            path = Path(directory) / "klines/1m_ZEC-USDT-SWAP.jsonl"
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            rows[-1]["confirm"] = 0
            rows[-1]["close"] = 0
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            manifest = downloader.download("ZEC-USDT-SWAP", ("1m",), days=1, end_ms=END_MS)
            summary = manifest["files"]["klines/1m_ZEC-USDT-SWAP.jsonl"]
            self.assertEqual(summary["downloaded_records"], 1)
            self.assertTrue(summary["complete"])
            latest = json.loads(path.read_text().splitlines()[-1])
            self.assertEqual(latest["confirm"], 1)
            self.assertEqual(latest["close"], 100.0)


if __name__ == "__main__":
    unittest.main()
