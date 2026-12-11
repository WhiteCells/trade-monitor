"""Read-only health report for a local market-data directory.

The report answers the questions an operator actually asks after a restart:
are the candle files continuous, how old is the newest closed candle, is the
live snapshot still updating, and did the collector log recent errors?
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from trade.infrastructure.storage import valid_candle

BAR_MS = {
    "1m": 60_000, "3m": 180_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000,
    "1H": 3_600_000, "2H": 7_200_000, "4H": 14_400_000, "6H": 21_600_000,
    "12H": 43_200_000, "1D": 86_400_000, "1W": 604_800_000, "1M": 2_592_000_000,
    "1Y": 31_536_000_000,
}


def _iso(ts: int) -> str:
    return datetime.fromtimestamp(ts / 1000, tz=UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _age_seconds(record: dict[str, Any], now: datetime) -> float | None:
    stamp = record.get("time")
    if not stamp:
        return None
    try:
        observed = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    if observed.tzinfo is None:
        observed = observed.replace(tzinfo=UTC)
    return (now - observed.astimezone(UTC)).total_seconds()


def read_candles(path: Path, *, limit: int | None = None) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Read a kline file in either layout, keeping the newest value per ts."""
    candles: dict[int, dict[str, Any]] = {}
    stats = {"lines": 0, "invalid": 0, "duplicates": 0, "snapshot_lines": 0}
    if not path.exists():
        return [], stats
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            stats["lines"] += 1
            try:
                row = json.loads(line)
            except ValueError:
                stats["invalid"] += 1
                continue
            if not isinstance(row, dict):
                stats["invalid"] += 1
                continue
            if isinstance(row.get("data"), list):
                stats["snapshot_lines"] += 1
                for item in row["data"]:
                    candle = valid_candle(item)
                    if candle is None:
                        stats["invalid"] += 1
                        continue
                    if candle["ts"] in candles:
                        stats["duplicates"] += 1
                    candles[candle["ts"]] = candle
                continue
            candle = valid_candle(row)
            if candle is None:
                stats["invalid"] += 1
                continue
            if candle["ts"] in candles:
                stats["duplicates"] += 1
            candles[candle["ts"]] = candle
    ordered = [candles[ts] for ts in sorted(candles)]
    if limit is not None:
        ordered = ordered[-limit:]
    return ordered, stats


def inspect_instrument(root: str | Path, inst_id: str, bars: Iterable[str],
                       now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    base = Path(root)
    result: dict[str, Any] = {"instrument": inst_id, "root": str(root), "bars": {}}
    for bar in bars:
        duration = BAR_MS.get(bar)
        path = base / "klines" / f"{bar}_{inst_id}.jsonl"
        if duration is None:
            result["bars"][bar] = {"candles": 0, "issues": [f"未知周期 {bar}"]}
            continue
        candles, stats = read_candles(path)
        live_path = base / "klines" / "live" / f"{bar}_{inst_id}.json"
        live_age = None
        live_rows = 0
        if live_path.exists():
            try:
                live = json.loads(live_path.read_text())
            except (OSError, ValueError):
                live = None
            if isinstance(live, dict):
                live_age = _age_seconds(live, now)
                live_rows = len(live.get("data") or [])
        entry: dict[str, Any] = {
            "file": str(path),
            "compact": stats["snapshot_lines"] == 0,
            "candles": len(candles),
            "lines": stats["lines"],
            "invalid_lines": stats["invalid"],
            "duplicate_rows": stats["duplicates"],
            "live_snapshot_rows": live_rows,
            "live_age_seconds": None if live_age is None else round(live_age, 1),
        }
        if candles:
            gaps = 0
            first_bad = None
            for index in range(1, len(candles)):
                if candles[index]["ts"] - candles[index - 1]["ts"] != duration:
                    gaps += 1
                    if first_bad is None:
                        first_bad = candles[index - 1]["ts"]
            last = candles[-1]
            entry.update({
                "first": _iso(candles[0]["ts"]),
                "last_closed": _iso(last["ts"]),
                "last_close": last["close"],
                "gaps": gaps,
                "first_gap_after": _iso(first_bad) if first_bad else None,
                "candle_age_seconds": round(max(0.0, (now.timestamp() * 1000 - (last["ts"] + duration)) / 1000), 1),
            })
            issues = []
            if gaps:
                issues.append(f"{gaps} 处缺口")
            if stats["snapshot_lines"]:
                issues.append("仍是旧快照格式，建议运行 compact-data")
            if entry["candle_age_seconds"] > duration / 1000 * 3:
                issues.append("已收盘K线超过3根周期未更新")
            entry["issues"] = issues
        else:
            entry["issues"] = ["没有K线数据"]
        result["bars"][bar] = entry
    errors_path = base / "collection_errors"
    recent_errors = []
    if errors_path.exists():
        cutoff = now.timestamp() - 3600
        for file in sorted(errors_path.glob("*.jsonl")):
            try:
                lines = file.read_text(encoding="utf-8").splitlines()[-5:]
            except OSError:
                continue
            for line in lines:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                stamp = row.get("time")
                try:
                    observed = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
                except (TypeError, ValueError):
                    continue
                if observed.timestamp() >= cutoff:
                    recent_errors.append({"source": file.stem, **row})
    result["recent_errors"] = recent_errors[-10:]
    result["healthy"] = all(not entry["issues"] for entry in result["bars"].values())
    return result
