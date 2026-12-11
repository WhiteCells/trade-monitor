"""Download paginated OKX market history into an auditable local dataset."""

from __future__ import annotations

import json
import math
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from trade.infrastructure.okx_client import OkxApiError, OkxClient
from trade.infrastructure.storage import safe_name

HISTORY_SCHEMA_VERSION = 2

# These periods use a UTC-aligned grid (also identical in UTC+8).
_BAR_INTERVAL_MS = {
    "1s": 1_000,
    **{f"{minutes}m": minutes * 60_000 for minutes in (1, 3, 5, 15, 30)},
    **{f"{hours}H": hours * 3_600_000 for hours in (1, 2, 4)},
}


@dataclass
class _CandleDownload:
    rows: list[dict[str, Any]]
    downloaded_records: int
    stop_reason: str
    error: str | None = None
    downloaded_from: int | None = None
    downloaded_to: int | None = None


def _read_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("expected an object")
            except ValueError as exc:
                raise ValueError(f"invalid JSONL at {path}:{line_number}: {exc}") from exc
            yield row


def _missing_ranges(
    rows: dict[int, dict[str, Any]], start_ms: int, end_ms: int, interval: int,
    *, refresh_unconfirmed: bool = False,
) -> list[tuple[int, int]]:
    """Return contiguous gaps on the candle grid, with inclusive endpoints."""
    first = -(-start_ms // interval) * interval
    ranges = []
    gap_start = None
    for timestamp in range(first, end_ms + 1, interval):
        row = rows.get(timestamp)
        missing = row is None or (refresh_unconfirmed and row.get("confirm") != 1)
        if missing and gap_start is None:
            gap_start = timestamp
        elif not missing and gap_start is not None:
            ranges.append((gap_start, timestamp - interval))
            gap_start = None
    if gap_start is not None:
        ranges.append((gap_start, end_ms // interval * interval))
    return ranges


def _now_ms() -> int:
    return int(datetime.now(UTC).timestamp() * 1000)


def _iso_from_ms(value: int | None) -> str | None:
    if value is None:
        return None
    return datetime.fromtimestamp(value / 1000, tz=UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _write_json_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


class HistoryDownloader:
    """Fetch public OKX history and merge it into stable JSONL files."""

    def __init__(
        self,
        client: OkxClient,
        root: str | Path = "history",
        *,
        page_delay: float = 0.12,
        max_pages: int = 10_000,
        max_retries: int = 3,
    ):
        if max_pages <= 0 or max_retries < 0:
            raise ValueError("max_pages must be positive and max_retries must be nonnegative")
        self.client = client
        self.root = Path(root)
        self.page_delay = max(0.0, page_delay)
        self.max_pages = max_pages
        self.max_retries = max_retries
        self._requested_pages = 0
        self._retries = 0

    def download(
        self,
        inst_id: str,
        bars: Iterable[str],
        *,
        days: float = 365.0,
        max_trades: int = 5_000,
        end_ms: int | None = None,
        progress: Callable[[str], None] | None = None,
        include_aux: bool = True,
    ) -> dict[str, Any]:
        if not math.isfinite(days) or days <= 0:
            raise ValueError("days must be positive")
        if max_trades <= 0:
            raise ValueError("max_trades must be positive")

        self._requested_pages = 0
        self._retries = 0
        end_ms = _now_ms() if end_ms is None else end_ms
        start_ms = end_ms - int(days * 86_400_000)
        selected_bars = tuple(dict.fromkeys(bar for bar in bars if bar))
        if not selected_bars:
            raise ValueError("at least one candle bar is required")

        manifest: dict[str, Any] = {
            "schema_version": HISTORY_SCHEMA_VERSION,
            "downloaded_at": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "inst_id": inst_id,
            "requested_start": _iso_from_ms(start_ms),
            "requested_end": _iso_from_ms(end_ms),
            "requested_days": days,
            "max_trades_requested": max_trades,
            "sources": {
                "candles": "GET /api/v5/market/history-candles",
                "trades": "GET /api/v5/market/history-trades",
                "funding_rate": "GET /api/v5/public/funding-rate-history",
                "order_book": "GET /api/v5/market/books",
                "instrument": "GET /api/v5/public/instruments",
            },
            "limitations": [
                "K 线历史接口可回补最近数年；1s K 线仅支持最近 3 个月。",
                "资金费率历史接口最多提供最近 3 个月。",
                "成交历史接口最多提供最近 3 个月，按 tradeId 分页，并由 max_trades 限制单次下载量。",
                "订单簿接口只返回当前快照，OKX 公共 REST API 不提供历史订单簿回补。",
            ],
            "files": {},
            "errors": [],
            "warnings": [],
        }

        try:
            instrument = self.client.request(
                "GET",
                "/api/v5/public/instruments",
                params={"instType": "SWAP", "instId": inst_id},
            ).get("data", [{}])
            value = instrument[0] if instrument else {}
            path = self.root / "metadata" / f"{safe_name(inst_id)}.json"
            _write_json_atomic(path, value)
            manifest["files"][str(path.relative_to(self.root))] = {"records": 1}
        except (OkxApiError, OSError, ValueError) as exc:
            manifest["errors"].append({"dataset": "instrument", "error": str(exc)})

        for bar in selected_bars:
            if progress:
                progress(f"K 线 {bar}")
            try:
                path = self.root / "klines" / f"{safe_name(bar)}_{safe_name(inst_id)}.jsonl"
                result = self._download_candles(inst_id, bar, start_ms, end_ms, path, progress)
                rows = result.rows
                file_count = self._merge_jsonl(path, rows, lambda row: row["ts"], lambda row: row["ts"])
                path.with_suffix(".jsonl.partial").unlink(missing_ok=True)
                summary = self._dataset_summary(
                    rows, file_count, timestamp_key="ts",
                )
                summary["downloaded_records"] = result.downloaded_records
                summary["range_from"] = summary["downloaded_from"]
                summary["range_to"] = summary["downloaded_to"]
                summary["downloaded_from"] = _iso_from_ms(result.downloaded_from)
                summary["downloaded_to"] = _iso_from_ms(result.downloaded_to)
                summary["range_records"] = len(rows)
                summary["stop_reason"] = result.stop_reason
                interval = _BAR_INTERVAL_MS.get(bar)
                if interval:
                    missing = _missing_ranges({row["ts"]: row for row in rows}, start_ms, end_ms, interval)
                    first_timestamp = -(-start_ms // interval) * interval
                    summary["expected_records"] = max(0, (end_ms - first_timestamp) // interval + 1)
                    summary["missing_records"] = sum((last - first) // interval + 1 for first, last in missing)
                    summary["missing_ranges"] = [
                        {"from": _iso_from_ms(first), "to": _iso_from_ms(last)} for first, last in missing
                    ]
                    summary["complete"] = not missing and result.error is None
                else:
                    summary["complete"] = bool(rows) and result.stop_reason == "start_reached" and result.error is None
                manifest["files"][str(path.relative_to(self.root))] = summary
                if not summary["complete"]:
                    manifest["errors"].append({
                        "dataset": f"klines:{bar}",
                        "error": result.error or f"K 线未覆盖完整请求区间：{result.stop_reason}，缺少 {summary.get('missing_records', '未知')} 根",
                    })
                if progress:
                    progress(f"K 线 {bar}：区间内 {len(rows)} 根，新增/刷新 {result.downloaded_records} 根，完整={summary['complete']}")
            except (OkxApiError, OSError, ValueError) as exc:
                manifest["errors"].append({"dataset": f"klines:{bar}", "error": str(exc)})

        if not include_aux:
            manifest["warnings"].append({
                "dataset": "trades,funding_rate,order_book",
                "warning": "本次仅下载K线，未获取逐笔成交、资金费率和订单簿快照。",
            })
            manifest["api_page_requests"] = self._requested_pages
            manifest["api_retries"] = self._retries
            _write_json_atomic(self.root / "manifest.json", manifest)
            return manifest

        if progress:
            progress(f"历史成交（最多 {max_trades} 条）")
        try:
            rows = self._download_trades(inst_id, start_ms, max_trades, end_ms)
            path = self.root / "trades" / f"{safe_name(inst_id)}.jsonl"
            file_count = self._merge_jsonl(path, rows, lambda row: row["trade_id"], self._trade_sort_key)
            manifest["files"][str(path.relative_to(self.root))] = self._dataset_summary(
                rows, file_count, timestamp_key="timestamp",
            )
            if len(rows) >= max_trades:
                manifest["warnings"].append({"dataset": "trades", "warning": f"仅下载最多 {max_trades} 条逐笔成交样本，不代表完整时间区间。"})
        except (OkxApiError, OSError, ValueError) as exc:
            manifest["errors"].append({"dataset": "trades", "error": str(exc)})

        if progress:
            progress("资金费率历史")
        try:
            rows = self._download_funding_rates(inst_id, start_ms, end_ms)
            path = self.root / "funding_rates" / f"{safe_name(inst_id)}.jsonl"
            file_count = self._merge_jsonl(path, rows, lambda row: row["funding_time"], lambda row: row["funding_time"])
            manifest["files"][str(path.relative_to(self.root))] = self._dataset_summary(
                rows, file_count, timestamp_key="funding_time",
            )
        except (OkxApiError, OSError, ValueError) as exc:
            manifest["errors"].append({"dataset": "funding_rate", "error": str(exc)})

        if days > 90:
            manifest["warnings"].append({"dataset": "trades,funding_rate", "warning": "公共 REST 的逐笔成交和资金费率历史仅保留近 3 个月，全年完整性检查仅针对 K 线。"})

        if progress:
            progress("当前订单簿快照")
        try:
            book = self.client.order_book(inst_id, 400)
            path = self.root / "order_book" / f"{safe_name(inst_id)}.json"
            _write_json_atomic(path, {
                "downloaded_at": manifest["downloaded_at"],
                "inst_id": inst_id,
                "note": "OKX 公共 REST 接口仅提供当前订单簿快照。",
                "data": book,
            })
            manifest["files"][str(path.relative_to(self.root))] = {
                "records": 1,
                "kind": "current_snapshot",
            }
        except (OkxApiError, OSError, ValueError) as exc:
            manifest["errors"].append({"dataset": "order_book", "error": str(exc)})

        manifest["api_page_requests"] = self._requested_pages
        manifest["api_retries"] = self._retries
        manifest_path = self.root / "manifest.json"
        _write_json_atomic(manifest_path, manifest)
        return manifest

    def _request_page(self, path: str, params: dict[str, Any]) -> list[Any]:
        for attempt in range(self.max_retries + 1):
            if self._requested_pages and self.page_delay:
                time.sleep(self.page_delay)
            self._requested_pages += 1
            try:
                result = self.client.request("GET", path, params=params)
                rows = result.get("data")
                if not isinstance(rows, list):
                    raise OkxApiError(f"invalid history response for {path}: data must be a list")
                return rows
            except OkxApiError as exc:
                if not exc.retryable or attempt >= self.max_retries:
                    raise
                self._retries += 1
                time.sleep(min(2 ** attempt, 8))
        raise AssertionError("unreachable")

    def _download_candles(
        self, inst_id: str, bar: str, start_ms: int, end_ms: int, path: Path,
        progress: Callable[[str], None] | None = None,
    ) -> _CandleDownload:
        checkpoint = path.with_suffix(".jsonl.partial")
        rows = {
            int(row["ts"]): row
            for source in (path, checkpoint) for row in _read_jsonl(source)
            if start_ms <= int(row["ts"]) <= end_ms
        }
        interval = _BAR_INTERVAL_MS.get(bar)
        ranges = (
            _missing_ranges(rows, start_ms, end_ms, interval, refresh_unconfirmed=True)
            if interval else [(start_ms, end_ms)]
        )
        downloaded: set[int] = set()
        pages = 0
        stop_reason = "cached" if not ranges else "start_reached"
        error = None
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with checkpoint.open("a", encoding="utf-8") as handle:
                for range_start, range_end in reversed(ranges):
                    cursor = range_end + 1
                    while True:
                        if pages >= self.max_pages:
                            stop_reason = "max_pages"
                            error = f"K 线 {bar} 达到 {self.max_pages} 页限制，尚未完成请求区间"
                            break
                        page = self._request_page("/api/v5/market/history-candles", {
                            "instId": inst_id, "bar": bar, "limit": 300, "after": str(cursor),
                        })
                        pages += 1
                        if not page:
                            stop_reason = "history_exhausted"
                            break
                        timestamps: list[int] = []
                        for raw in page:
                            try:
                                timestamp = int(raw[0])
                                timestamps.append(timestamp)
                                if not range_start <= timestamp <= range_end:
                                    continue
                                row = {
                                    "ts": timestamp,
                                    "open": float(raw[1]), "high": float(raw[2]),
                                    "low": float(raw[3]), "close": float(raw[4]),
                                    "volume": float(raw[5]), "volume_currency": float(raw[6]),
                                    "volume_quote": float(raw[7]), "confirm": int(raw[8]),
                                }
                                if not all(math.isfinite(value) for value in row.values()):
                                    continue
                            except (IndexError, TypeError, ValueError):
                                continue
                            rows[timestamp] = row
                            downloaded.add(timestamp)
                            handle.write(json.dumps(row, separators=(",", ":")) + "\n")
                        handle.flush()
                        if progress and pages % 25 == 0:
                            progress(f"K 线 {bar}：已请求 {pages} 页，区间内已有 {len(rows)} 根，回溯至 {_iso_from_ms(min(timestamps)) if timestamps else '未知'}")
                        if not timestamps:
                            raise OkxApiError(f"K 线 {bar} 分页未返回有效时间戳")
                        oldest = min(timestamps)
                        if oldest >= cursor:
                            raise OkxApiError(f"K 线 {bar} 分页游标未前进：{cursor}")
                        if oldest <= range_start:
                            break
                        cursor = oldest
                    if error:
                        break
        except OkxApiError as exc:
            stop_reason = "request_error"
            error = str(exc)
        return _CandleDownload(
            list(rows.values()), len(downloaded), stop_reason, error,
            min(downloaded) if downloaded else None,
            max(downloaded) if downloaded else None,
        )

    def _download_trades(self, inst_id: str, start_ms: int, max_trades: int, end_ms: int) -> list[dict[str, Any]]:
        rows: dict[str, dict[str, Any]] = {}
        cursor: int | None = None
        for _ in range(self.max_pages):
            params: dict[str, Any] = {"instId": inst_id, "limit": 100}
            if cursor is not None:
                params["after"] = str(cursor)
                params["type"] = "1"
            else:
                params["after"] = str(end_ms + 1)
                params["type"] = "2"
            page = self._request_page("/api/v5/market/history-trades", params)
            if not page:
                break
            timestamps: list[int] = []
            trade_ids: list[int] = []
            for raw in page:
                try:
                    trade_id = str(raw["tradeId"])
                    timestamp = int(raw["ts"])
                    trade_ids.append(int(trade_id))
                    timestamps.append(timestamp)
                    if start_ms <= timestamp <= end_ms:
                        rows[trade_id] = {
                            "inst_id": raw.get("instId", inst_id),
                            "trade_id": trade_id,
                            "price": float(raw["px"]),
                            "size": float(raw["sz"]),
                            "side": raw["side"],
                            "source": raw.get("source"),
                            "timestamp": timestamp,
                        }
                except (KeyError, TypeError, ValueError):
                    continue
            if len(rows) >= max_trades:
                break
            if not timestamps or not trade_ids or min(timestamps) <= start_ms:
                break
            new_cursor = min(trade_ids)
            if cursor is not None and new_cursor >= cursor:
                break
            cursor = new_cursor
        return sorted(rows.values(), key=self._trade_sort_key, reverse=True)[:max_trades]

    def _download_funding_rates(self, inst_id: str, start_ms: int, end_ms: int) -> list[dict[str, Any]]:
        rows: dict[int, dict[str, Any]] = {}
        cursor = end_ms + 1
        for _ in range(self.max_pages):
            params: dict[str, Any] = {"instId": inst_id, "limit": 100}
            params["after"] = str(cursor)
            page = self._request_page("/api/v5/public/funding-rate-history", params)
            if not page:
                break
            timestamps: list[int] = []
            for raw in page:
                try:
                    timestamp = int(raw["fundingTime"])
                    timestamps.append(timestamp)
                    if start_ms <= timestamp <= end_ms:
                        rows[timestamp] = {
                            "inst_id": raw.get("instId", inst_id),
                            "funding_time": timestamp,
                            "funding_rate": float(raw["fundingRate"]),
                            "realized_rate": (
                                float(raw["realizedRate"])
                                if raw.get("realizedRate") not in (None, "")
                                else None
                            ),
                            "method": raw.get("method"),
                            "formula_type": raw.get("formulaType"),
                        }
                except (KeyError, TypeError, ValueError):
                    continue
            if not timestamps:
                break
            oldest = min(timestamps)
            if oldest <= start_ms:
                break
            if oldest >= cursor:
                break
            cursor = oldest
        return list(rows.values())

    @staticmethod
    def _trade_sort_key(row: dict[str, Any]) -> tuple[int, int]:
        try:
            trade_id = int(row.get("trade_id", 0))
        except (TypeError, ValueError):
            trade_id = 0
        return int(row.get("timestamp", 0)), trade_id

    def _merge_jsonl(
        self,
        path: Path,
        rows: Iterable[dict[str, Any]],
        identity: Callable[[dict[str, Any]], Any],
        sort_key: Callable[[dict[str, Any]], Any],
    ) -> int:
        updates = {identity(row): row for row in rows}
        merged: dict[Any, dict[str, Any]] = {}
        for existing in _read_jsonl(path):
            key = identity(existing)
            if key not in updates:
                merged[key] = existing
        merged.update(updates)
        ordered = sorted(merged.values(), key=sort_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            for row in ordered:
                handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
        temporary.replace(path)
        return len(ordered)

    @staticmethod
    def _dataset_summary(
        new_rows: list[dict[str, Any]], file_count: int, *, timestamp_key: str,
    ) -> dict[str, Any]:
        timestamps = [int(row[timestamp_key]) for row in new_rows if timestamp_key in row]
        return {
            "downloaded_records": len(new_rows),
            "file_records": file_count,
            "downloaded_from": _iso_from_ms(min(timestamps)) if timestamps else None,
            "downloaded_to": _iso_from_ms(max(timestamps)) if timestamps else None,
        }
