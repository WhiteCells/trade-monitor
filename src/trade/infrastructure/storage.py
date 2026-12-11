"""Minimal, crash-safe JSONL persistence for market data.

Two storage shapes are used:

* klines/<bar>_<inst>.jsonl keeps exactly one line per *closed* candle and is
  append-only. Values are never rewritten, so a restart simply resumes.
* klines/live/<bar>_<inst>.json keeps the newest raw snapshot (including the
  still-forming candle) and is replaced atomically on every poll.

The older snapshot-per-poll layout (one JSON line holding {"time": ..., "data": [...]})
is still readable, so existing data directories keep working; migrate them
in place by rewriting one line per closed candle.
"""

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value)


def write_json_atomic(path: Path, value: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(temporary, path)
    return path


def valid_candle(row: Any) -> dict[str, Any] | None:
    """Return a normalised candle, or None when the row is unusable."""
    if not isinstance(row, dict):
        return None
    try:
        ts = int(row["ts"])
        values = {key: float(row[key]) for key in ("open", "high", "low", "close", "volume")}
        volume_currency = float(row.get("volume_currency", 0.0) or 0.0)
        volume_quote = float(row.get("volume_quote", 0.0) or 0.0)
    except (KeyError, TypeError, ValueError):
        return None
    if ts < 0 or not all(math.isfinite(value) for value in values.values()):
        return None
    if min(values["open"], values["high"], values["low"], values["close"]) <= 0:
        return None
    if values["low"] > min(values["open"], values["close"]) or values["high"] < max(values["open"], values["close"]):
        return None
    if values["volume"] < 0 or volume_currency < 0 or volume_quote < 0:
        return None
    return {
        "ts": ts,
        **values,
        "volume_currency": volume_currency,
        "volume_quote": volume_quote,
        "confirm": 1 if int(row.get("confirm", 1)) else 0,
    }


def compact_kline_file(path: Path, *, dry_run: bool = False) -> dict[str, Any]:
    """Rewrite a kline file as one line per candle, keeping the newest value.

    Handles both the legacy snapshot-per-poll layout and mixed files. The
    rewrite goes through a temporary file, so an interrupted run leaves the
    original intact.
    """
    before_bytes = path.stat().st_size
    candles: dict[int, dict[str, Any]] = {}
    snapshot_lines = candle_lines = invalid = 0
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                invalid += 1
                continue
            if not isinstance(row, dict):
                invalid += 1
                continue
            if isinstance(row.get("data"), list):
                snapshot_lines += 1
                for item in row["data"]:
                    candle = valid_candle(item)
                    if candle is None or candle["confirm"] != 1:
                        invalid += 1
                        continue
                    candles[candle["ts"]] = candle
                continue
            candle = valid_candle(row)
            if candle is None or candle["confirm"] != 1:
                invalid += 1
                continue
            candle_lines += 1
            candles[candle["ts"]] = candle
    ordered = [candles[ts] for ts in sorted(candles)]
    result = {
        "file": str(path),
        "before_bytes": before_bytes,
        "snapshot_lines": snapshot_lines,
        "candle_lines": candle_lines,
        "invalid_lines": invalid,
        "kept_candles": len(ordered),
        "after_bytes": before_bytes,
    }
    if dry_run or not ordered:
        return result
    temporary = path.with_suffix(path.suffix + ".compact")
    with temporary.open("w", encoding="utf-8") as handle:
        for candle in ordered:
            handle.write(json.dumps(candle, ensure_ascii=False, separators=(",", ":")) + "\n")
    os.replace(temporary, path)
    result["after_bytes"] = path.stat().st_size
    return result


class JsonlStore:
    def __init__(self, root: str | Path = "data"):
        self.root = Path(root)
        self._last_ts: dict[Path, int] = {}
        self._known: dict[Path, set[int]] = {}

    # ------------------------------------------------------------------ paths
    def kline_path(self, bar: str, inst_id: str) -> Path:
        return self.root / "klines" / f"{safe_name(bar)}_{safe_name(inst_id)}.jsonl"

    def live_kline_path(self, bar: str, inst_id: str) -> Path:
        return self.root / "klines" / "live" / f"{safe_name(bar)}_{safe_name(inst_id)}.json"

    # ------------------------------------------------------------------ writes
    def append(self, category: str, name: str, record: dict[str, Any]) -> Path:
        path = self.root / category / f"{safe_name(name)}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
            handle.flush()
        return path

    def append_indicator(self, indicator: str, bar: str, inst_id: str, record: dict[str, Any]) -> Path:
        path = self.root / "indicators" / safe_name(indicator) / safe_name(bar) / f"{safe_name(inst_id)}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
            handle.flush()
        return path

    def append_candles(self, bar: str, inst_id: str, candles: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        """Append closed candles newer than the stored tail exactly once.

        The newest stored timestamp is cached per file so a one-second poll loop
        does not re-scan the whole history. Only confirmed rows are stored; the
        forming candle lives in the live snapshot instead.
        """
        path = self.kline_path(bar, inst_id)
        last = self.last_candle_ts(bar, inst_id)
        fresh: dict[int, dict[str, Any]] = {}
        for raw in candles:
            candle = valid_candle(raw)
            if candle is None or candle["confirm"] != 1:
                continue
            if candle["ts"] <= last:
                # Only a missing older bar is worth a rewrite; bars already
                # stored are ignored so polling does not duplicate rows.
                if candle["ts"] in self._known_ts(path):
                    continue
            fresh[candle["ts"]] = candle
        # Recovered bars (older than the tail but missing) trigger a sorted
        # rewrite instead of an out-of-order append.
        needs_sort = any(ts <= last for ts in fresh)
        if not fresh:
            return []
        ordered = [fresh[ts] for ts in sorted(fresh)]
        path.parent.mkdir(parents=True, exist_ok=True)
        if needs_sort:
            self._rewrite_sorted(path, fresh)
            self._known.pop(path, None)
            self._last_ts[path] = self._scan_last_ts(path)
            return ordered
        with path.open("a", encoding="utf-8") as handle:
            for candle in ordered:
                handle.write(json.dumps(candle, ensure_ascii=False, separators=(",", ":")) + "\n")
            handle.flush()
        known = self._known_ts(path)
        known.update(int(candle["ts"]) for candle in ordered)
        self._last_ts[path] = ordered[-1]["ts"]
        return ordered

    def _known_ts(self, path: Path) -> set[int]:
        """Timestamps already stored in a kline file (cached per process)."""
        cached = self._known.get(path)
        if cached is not None:
            return cached
        values: set[int] = set()
        if path.exists():
            with path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(row, dict) and "ts" in row:
                        try:
                            values.add(int(row["ts"]))
                        except (TypeError, ValueError):
                            continue
        self._known[path] = values
        return values

    def _rewrite_sorted(self, path: Path, fresh: dict[int, dict[str, Any]]) -> None:
        """Merge new rows into the file and rewrite it in timestamp order."""
        merged: dict[int, dict[str, Any]] = {}
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict) and "ts" in row:
                    merged[int(row["ts"])] = row
        merged.update(fresh)
        temporary = path.with_suffix(path.suffix + ".sorted")
        with temporary.open("w", encoding="utf-8") as handle:
            for ts in sorted(merged):
                handle.write(json.dumps(merged[ts], ensure_ascii=False, separators=(",", ":")) + "\n")
        os.replace(temporary, path)

    def last_candle_ts(self, bar: str, inst_id: str) -> int:
        path = self.kline_path(bar, inst_id)
        cached = self._last_ts.get(path)
        if cached is not None:
            return cached
        last = self._scan_last_ts(path)
        self._last_ts[path] = last
        return last

    @staticmethod
    def _scan_last_ts(path: Path) -> int:
        """Read only the final complete line; tolerate a truncated write.

        Returns -1 when the file holds no usable candle, so timestamp 0 is not
        mistaken for "nothing stored".
        """
        if not path.exists():
            return -1
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            position = handle.tell()
            block = b""
            while position > 0:
                step = min(4096, position)
                position -= step
                handle.seek(position)
                block = handle.read(step) + block
                lines = [line for line in block.splitlines() if line.strip()]
                if position > 0 and len(lines) < 2:
                    continue
                for line in reversed(lines):
                    try:
                        row = json.loads(line)
                    except (ValueError, UnicodeDecodeError):
                        continue
                    if not isinstance(row, dict):
                        continue
                    if isinstance(row.get("data"), list):
                        return max((int(item["ts"]) for item in row["data"]
                                    if isinstance(item, dict) and "ts" in item), default=-1)
                    if "ts" in row:
                        try:
                            return int(row["ts"])
                        except (TypeError, ValueError):
                            continue
                if position == 0:
                    return -1
        return -1

    def write_live_candles(self, bar: str, inst_id: str, candles: Iterable[dict[str, Any]], stamp: str) -> Path:
        rows = [candle for raw in candles if (candle := valid_candle(raw)) is not None]
        rows.sort(key=lambda row: row["ts"])
        return write_json_atomic(self.live_kline_path(bar, inst_id), {"time": stamp, "data": rows})

    # ------------------------------------------------------------------- state
    def load_state(self, category: str, name: str) -> dict[str, Any]:
        path = self.root / "state" / safe_name(category) / f"{safe_name(name)}.json"
        if not path.exists():
            return {}
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return {}
        return value if isinstance(value, dict) else {}

    def save_state(self, category: str, name: str, record: dict[str, Any]) -> Path:
        return write_json_atomic(
            self.root / "state" / safe_name(category) / f"{safe_name(name)}.json", record
        )
