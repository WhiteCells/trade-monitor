"""Configurable multi-timeframe feature collection.

Only the instruments listed in the configuration are collected, and each
timeframe is polled on its own schedule so a 3-second loop does not flood the
API. For every closed candle the collector stores RSI, MACD, volume, multi-level
support/resistance and the period high/low, plus the instrument-level funding
rate and long/short account ratio.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from trade.domain.indicators import calculate_snapshot
from trade.infrastructure.okx_client import OkxApiError, OkxClient
from trade.infrastructure.storage import JsonlStore, utc_now, write_json_atomic

logger = logging.getLogger("trade.collector")

BAR_MS = {
    "1m": 60_000, "3m": 180_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000,
    "1H": 3_600_000, "2H": 7_200_000, "4H": 14_400_000, "6H": 21_600_000,
    "12H": 43_200_000, "1D": 86_400_000, "1W": 604_800_000, "1M": 2_592_000_000,
    "1Y": 31_536_000_000,
}

# OKX has no native yearly candle, so 1Y is built from monthly bars.
SOURCE_BAR = {"1Y": "1M"}

# Minimum seconds between fetches for a timeframe. It is a floor only: the
# operator's data.interval_seconds always wins when it is larger, so a 30s
# setting means every timeframe is polled at least every 30 seconds and no
# timeframe is fetched faster than the underlying candle can change.
DEFAULT_SCHEDULE = {
    "1m": 1, "3m": 3, "5m": 5, "15m": 15, "30m": 30,
    "1H": 60, "2H": 120, "4H": 240, "6H": 360, "12H": 720,
    "1D": 1440, "1W": 10080, "1M": 43200, "1Y": 525600,
}

# Timeframes whose every-cycle refresh drives the dashboard price column.
LIVE_BARS = ("1m",)

LOOKBACKS = (20, 60, 120)
SWING_NEIGHBOURS = 2


def _iso(ts: int | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts / 1000, tz=UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def group_yearly(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate monthly candles into complete UTC calendar years."""
    buckets: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        if int(row.get("confirm", 1)) != 1:
            continue
        year = datetime.fromtimestamp(int(row["ts"]) / 1000, tz=UTC).year
        buckets.setdefault(year, []).append(row)
    result: list[dict[str, Any]] = []
    for year in sorted(buckets):
        chunk = sorted(buckets[year], key=lambda row: row["ts"])
        if len(chunk) != 12:
            continue  # partial year (first or current) is not a yearly candle
        result.append({
            "ts": chunk[0]["ts"],
            "open": chunk[0]["open"],
            "high": max(row["high"] for row in chunk),
            "low": min(row["low"] for row in chunk),
            "close": chunk[-1]["close"],
            "volume": sum(row["volume"] for row in chunk),
            "volume_currency": sum(row.get("volume_currency", 0.0) for row in chunk),
            "volume_quote": sum(row.get("volume_quote", 0.0) for row in chunk),
            "confirm": 1,
        })
    return result


def period_extremes(candles: Sequence[dict[str, Any]], lookbacks: Iterable[int] = LOOKBACKS) -> dict[str, Any]:
    """High/low of the whole window and of each lookback segment."""
    if not candles:
        return {}
    def window_row(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
        high_bar = max(rows, key=lambda row: row["high"])
        low_bar = min(rows, key=lambda row: row["low"])
        return {"high": high_bar["high"], "high_ts": int(high_bar["ts"]),
                "low": low_bar["low"], "low_ts": int(low_bar["ts"])}
    whole = window_row(candles)
    segments = {}
    for size in lookbacks:
        if len(candles) >= size:
            segments[str(size)] = window_row(candles[-size:])
    return {"period": whole, "segments": segments}


def swing_levels(candles: Sequence[dict[str, Any]], lookback: int, *, neighbours: int = SWING_NEIGHBOURS,
                 limit: int = 3) -> dict[str, list[float]]:
    """Most recent swing highs/lows inside the lookback window."""
    rows = candles[-lookback:] if len(candles) > lookback else list(candles)
    supports: list[float] = []
    resistances: list[float] = []
    for index in range(neighbours, len(rows) - neighbours):
        low = rows[index]["low"]
        high = rows[index]["high"]
        if all(low <= rows[index - step]["low"] and low <= rows[index + step]["low"]
               for step in range(1, neighbours + 1)):
            supports.append(low)
        if all(high >= rows[index - step]["high"] and high >= rows[index + step]["high"]
               for step in range(1, neighbours + 1)):
            resistances.append(high)
    price = rows[-1]["close"] if rows else 0.0
    below = sorted({level for level in supports if level <= price}, reverse=True)[:limit]
    above = sorted({level for level in resistances if level >= price})[:limit]
    return {"supports": below, "resistances": above}


def multi_levels(candles: Sequence[dict[str, Any]], lookbacks: Iterable[int] = LOOKBACKS) -> dict[str, Any]:
    """Support/resistance grouped by lookback, plus the nearest levels."""
    result: dict[str, Any] = {"by_lookback": {}, "supports": [], "resistances": []}
    price = float(candles[-1]["close"]) if candles else 0.0
    for size in lookbacks:
        if len(candles) < max(10, size // 2):
            continue
        levels = swing_levels(candles, size)
        result["by_lookback"][str(size)] = levels
        result["supports"].extend(levels["supports"])
        result["resistances"].extend(levels["resistances"])
    result["supports"] = sorted(set(result["supports"]), reverse=True)[:5]
    result["resistances"] = sorted(set(result["resistances"]))[:5]
    result["nearest_support"] = result["supports"][0] if result["supports"] else None
    result["nearest_resistance"] = result["resistances"][0] if result["resistances"] else None
    result["distance_to_support_pct"] = (
        round((price / result["nearest_support"] - 1) * 100, 3)
        if result["nearest_support"] and price else None)
    return result


def feature_snapshot(candles: Sequence[dict[str, Any]], *, inst_id: str, bar: str,
                     funding: dict[str, Any] | None = None,
                     long_short: dict[str, Any] | None = None) -> dict[str, Any]:
    """All requested indicators for the newest closed candle of one timeframe."""
    if not candles:
        raise ValueError("no candles")
    values = calculate_snapshot(candles)
    last = candles[-1]
    extremes = period_extremes(candles)
    levels = multi_levels(candles)
    return {
        "time": utc_now(),
        "inst_id": inst_id,
        "bar": bar,
        "candle_ts": int(last["ts"]),
        "candle_time": _iso(int(last["ts"])),
        "price": last["close"],
        "candles": len(candles),
        "rsi": values["rsi"],
        "macd": values["macd"],
        "volume": values["volume"],
        "ma": values["ma"],
        "atr": values["atr"],
        "period_high": extremes.get("period", {}).get("high"),
        "period_low": extremes.get("period", {}).get("low"),
        "period_high_time": _iso(extremes.get("period", {}).get("high_ts")),
        "period_low_time": _iso(extremes.get("period", {}).get("low_ts")),
        "segments": extremes.get("segments", {}),
        "levels": levels,
        "funding_rate": (funding or {}).get("fundingRate"),
        "funding_time": (funding or {}).get("fundingTime"),
        "long_short_ratio": (long_short or {}).get("ratio"),
        "long_short_time": (long_short or {}).get("ts"),
    }


class FeatureCollector:
    """Collect the configured instruments and timeframes on per-bar schedules."""

    def __init__(self, client: OkxClient, store_root: str | Path, instruments: Sequence[str],
                 bars: Sequence[str], *, interval: float = 3.0, limit: int = 300,
                 schedule: dict[str, float] | None = None,
                 derivative_interval: float = 60.0, max_requests_per_cycle: int = 24,
                 max_parallel: int = 6,
                 max_retries: int = 2, retry_backoff: float = 0.5, live_refresh_seconds: float | None = None,
                 cycle_budget_seconds: float = 15.0,
                 sleep: Callable[[float], None] = time.sleep):
        unknown = [bar for bar in bars if bar not in BAR_MS]
        if unknown:
            raise ValueError(f"unsupported bars: {unknown}")
        if not instruments:
            raise ValueError("at least one instrument is required")
        self.client = client
        self.store = JsonlStore(store_root)
        self.instruments = tuple(dict.fromkeys(instruments))
        self.bars = tuple(dict.fromkeys(bars))
        # interval: how often the loop wakes up. loop_tick: how often each
        # timeframe is fetched (the operator setting), capped by its candle length.
        self.interval = max(1.0, interval)
        self.loop_tick = min(1.0, self.interval)
        self.limit = limit
        self.schedule = dict(DEFAULT_SCHEDULE, **(schedule or {}))
        self.derivative_interval = max(5.0, derivative_interval)
        # Per-cycle budget: enough requests to cover every timeframe of a small
        # universe without letting one cycle run for minutes. The wall-clock cap
        # keeps the loop responsive; queue order guarantees every timeframe is
        # reached eventually.
        self.max_requests_per_cycle = max(1, max_requests_per_cycle)
        # Requests are HTTP round trips through the proxy (~0.4s each), so a
        # sequential cycle cannot keep up with a 1s interval. Fetching runs in
        # parallel waves; storage stays on the collector thread.
        self.max_parallel = max(1, max_parallel)
        self.cycle_budget_seconds = max(2.0, float(cycle_budget_seconds))
        self._sleep = sleep
        self._last_fetch: dict[tuple[str, str], float] = {}
        self._last_closed: dict[tuple[str, str], int] = {}
        self._failures: dict[tuple[str, str], int] = {}
        self._live_written: dict[tuple[str, str], float] = {}
        # None keeps the live snapshot cadence aligned with data.interval_seconds.
        self.live_refresh_seconds = (
            max(1.0, float(live_refresh_seconds)) if live_refresh_seconds is not None else None
        )
        self.max_retries = max(1, max_retries)
        self.retry_backoff = max(0.0, retry_backoff)
        self._derivatives: dict[str, dict[str, Any]] = {}
        self._last_derivative: dict[str, float] = {}
        self.last_run_at: str | None = None
        self.last_run_seconds: float | None = None
        self.last_error: str | None = None
        self.consecutive_failures = 0
        self.last_written = 0
        self.total_written = 0
        self.requests = 0
        self.stored = 0
        self._latest: dict[str, dict[str, Any]] = self._load_latest()

    def _load_latest(self) -> dict[str, dict[str, Any]]:
        """Seed the in-memory latest snapshots from disk after a restart."""
        result: dict[str, dict[str, Any]] = {}
        folder = self.store.root / "features" / "latest"
        if not folder.exists():
            return result
        for path in folder.glob("*.json"):
            try:
                value = json.loads(path.read_text())
            except (OSError, ValueError):
                continue
            if isinstance(value, dict) and value.get("inst_id") and value.get("bar"):
                result[f"{value['bar']}|{value['inst_id']}"] = value
        return result

    def latest_rows(self) -> list[dict[str, Any]]:
        """Latest snapshot per (instrument, timeframe), ordered for display."""
        order = {bar: index for index, bar in enumerate(self.bars)}
        rows = list(self._latest.values())
        rows.sort(key=lambda row: (row.get("inst_id", ""), order.get(row.get("bar"), 99)))
        return rows

    # ------------------------------------------------------------------ status
    def status(self) -> dict[str, Any]:
        return {
            "enabled": True,
            "bar": ", ".join(self.bars),
            "bar_count": len(self.bars),
            "instruments": len(self.instruments),
            "interval_seconds": self.interval,
            "last_run_at": self.last_run_at,
            "last_run_seconds": self.last_run_seconds,
            "last_written": self.last_written,
            "total_written": self.total_written,
            "stored": self.stored,
            "requests": self.requests,
            "max_parallel": self.max_parallel,
            "last_error": self.last_error,
            "consecutive_failures": self.consecutive_failures,
            "root": str(self.store.root),
        }

    # ------------------------------------------------------------------- fetch
    def _due(self, key: tuple[str, str], now: float) -> bool:
        """Due when this timeframe's own poll interval elapsed.

        Comparing against the loop tick instead would mark *every* timeframe due
        on every tick, so a cycle would batch all of them (18 requests at ~0.4s
        each) and the 1s feed would only be reached every couple of seconds.
        """
        last = self._last_fetch.get(key)
        if last is None:
            return True
        return now - last >= self.poll_interval(key[1]) - 0.02

    def next_due_in(self) -> float:
        """Seconds until the earliest key becomes due (0 when work is pending)."""
        now = time.monotonic()
        waits: list[float] = []
        for inst_id in self.instruments:
            for bar in self.bars:
                last = self._last_fetch.get((inst_id, bar))
                if last is None:
                    return 0.0
                waits.append(max(0.0, self.poll_interval(bar) - (now - last)))
        return min(waits) if waits else 0.0

    def _derivative_due(self, inst_id: str) -> bool:
        last = self._last_derivative.get(inst_id)
        return last is None or time.monotonic() - last >= self.derivative_interval

    def _fetch_derivative(self, inst_id: str) -> dict[str, Any]:
        """Funding rate and long/short ratio — network only, runs in a wave."""
        data: dict[str, Any] = {}
        try:
            row = self.client.funding_rate(inst_id)
            if row:
                data["funding"] = {"fundingRate": row.get("fundingRate"),
                                   "fundingTime": row.get("fundingTime")}
        except (OkxApiError, OSError, ValueError):
            pass
        ccy = inst_id.split("-")[0]
        try:
            rows = self.client.request("GET", "/api/v5/rubik/stat/contracts/long-short-account-ratio",
                                       params={"ccy": ccy, "period": "1H"}).get("data", [])
            if rows:
                ts, ratio = rows[0][0], rows[0][1]
                data["long_short"] = {"ratio": float(ratio), "ts": int(ts)}
        except (OkxApiError, OSError, ValueError, IndexError, TypeError):
            pass
        return data

    def _derivative(self, inst_id: str) -> dict[str, Any]:
        """Cached derivative data; the wave normally fills this in advance."""
        now = time.monotonic()
        if inst_id in self._derivatives and now - self._last_derivative.get(inst_id, 0) < self.derivative_interval:
            return self._derivatives[inst_id]
        data = self._fetch_derivative(inst_id)
        self._derivatives[inst_id] = data
        self._last_derivative[inst_id] = now
        return data

    def _fetch_rows(self, inst_id: str, bar: str) -> list[dict[str, Any]]:
        """Network half of a collection step; safe to run in parallel waves."""
        source_bar = SOURCE_BAR.get(bar, bar)
        rows = self.client.candles(inst_id, source_bar, self.limit)
        if bar in SOURCE_BAR:
            rows = group_yearly(rows)
        return rows

    def _apply(self, inst_id: str, bar: str, rows: Sequence[dict[str, Any]]) -> int:
        """Storage half: klines, feature snapshot, in-memory latest map."""
        self.requests += 1
        if not rows:
            return 0
        stamp = utc_now()
        self.store.write_live_candles(bar, inst_id, rows, stamp)
        written = len(self.store.append_candles(bar, inst_id, rows))
        closed = [row for row in rows if int(row.get("confirm", 1)) == 1]
        if len(closed) < 30:
            return written
        last_closed_ts = int(closed[-1]["ts"])
        key = (inst_id, bar)
        previous = self._last_closed.get(key)
        if previous == last_closed_ts:
            # The candle has not closed yet. The snapshot still refreshes so the
            # dashboard price follows the configured interval, but never faster
            # than that setting. Klines stay append-only (written above).
            last_write = self._live_written.get(key)
            minimum = (
                self.live_refresh_seconds
                if self.live_refresh_seconds is not None
                else max(1.0, float(self.interval))
            )
            # A small tolerance keeps scheduling jitter (the loop wakes a few
            # milliseconds after the due time) from skipping a refresh, which
            # would otherwise show up as an every-other-second dashboard.
            if last_write is not None and time.monotonic() - last_write < minimum - 0.05:
                return written
        self._live_written[key] = time.monotonic()
        self._last_closed[key] = last_closed_ts
        derivatives = self._derivative(inst_id) if inst_id.endswith("-SWAP") else {}
        snapshot = feature_snapshot(closed, inst_id=inst_id, bar=bar,
                                    funding=derivatives.get("funding"),
                                    long_short=derivatives.get("long_short"))
        self.store.append("features/" + bar, inst_id, snapshot)
        write_json_atomic(self.store.root / "features" / "latest" / f"{bar}_{inst_id}.json", snapshot)
        self._latest[f"{bar}|{inst_id}"] = snapshot
        self.stored += 1
        return written


    def poll_interval(self, bar: str) -> float:
        """Seconds between two fetches of one instrument/timeframe.

        The operator setting (data.interval_seconds) is authoritative for every
        timeframe, but a timeframe is never polled more often than its candle
        length: refetching 5m data five times inside the same minute only repeats
        the same forming candle and burns the exchange rate limit.
        """
        return max(float(self.interval), float(self.schedule.get(bar, 1)))

    def _priority(self, key: tuple[str, str], now: float, order: int) -> tuple:
        """Rank due keys by how overdue they are relative to their own interval.

        Ranking on raw seconds lets fast timeframes (1m every 3s) crowd out slow
        ones: sixteen 1m keys are always overdue, so 1H/4H/1D never get their
        turn. Ranking on elapsed/interval gives every timeframe its fair share
        and the longest relative wait goes first. Ties keep the configured order.
        """
        last = self._last_fetch.get(key)
        if last is None:
            # Never fetched keys must get ahead of already-captured keys so a
            # newly added instrument cannot be starved by recurring live bars.
            # Live timeframes still lead among the initial batch so the price
            # column fills immediately.
            return (-1, 0 if key[1] in LIVE_BARS else 1, 0, order)
        interval = self.poll_interval(key[1])
        elapsed = now - last
        ratio = elapsed / interval
        # Due keys first (with a tolerance so a 1440s interval is not defeated by
        # float rounding), then the live feed, then the largest relative wait.
        # Ratio, not raw seconds, keeps the fast 1m feed from starving slower
        # timeframes; the live tier keeps the dashboard feed from being pushed
        # into a later wave and dropped at the cycle deadline.
        due = 0 if elapsed + 1e-3 >= interval else 1
        live = 0 if key[1] in LIVE_BARS else 1
        return (due, live, -ratio, order)

    def fair_share(self, bar: str) -> float:
        """Fraction of the request budget a timeframe receives with this mix."""
        total = sum(1.0 / self.poll_interval(item) for item in self.bars)
        return (1.0 / self.poll_interval(bar)) / total if total else 0.0

    def _expand_wave(self, wave: list[tuple[str, str]]) -> list[tuple[str, str, str]]:
        """Candle fetches for one wave (derivatives run as their own late wave)."""
        return [("candles", inst_id, bar) for inst_id, bar in wave]

    def _run_jobs_wave(self, wave: list[tuple[str, str]], errors: list[str],
                       fetched_bars: set[str] | None = None) -> tuple[int, int]:
        """Fetch and apply one wave; returns (processed, written)."""
        jobs = self._expand_wave(wave)
        results = self._run_jobs(jobs)
        processed = 0
        written = 0
        for (kind, inst_id, bar), (payload, failure, started) in zip(jobs, results, strict=True):
            if kind == "deriv":
                if failure is None and payload is not None:
                    self._derivatives[inst_id] = payload
                    self._last_derivative[inst_id] = time.monotonic()
                continue
            key = (inst_id, bar)
            if failure is None:
                self._last_fetch[key] = started
                try:
                    written += self._apply(inst_id, bar, payload or [])
                    self._failures.pop(key, None)
                    processed += 1
                    if fetched_bars is not None:
                        fetched_bars.add(bar)
                    continue
                except (OkxApiError, OSError, ValueError) as exc:
                    failure = exc
            self._record_failure(key, bar, inst_id, failure, errors)
        return processed, written

    def _refresh_derivatives(self) -> None:
        """Refresh funding/long-short for instruments whose cache expired."""
        pending = [inst_id for inst_id in self.instruments
                   if inst_id.endswith("-SWAP") and self._derivative_due(inst_id)]
        if not pending:
            return
        jobs = [("deriv", inst_id, "") for inst_id in pending[:self.max_parallel]]
        for (_, inst_id, _), (payload, failure, _started) in zip(
                jobs, self._run_jobs(jobs), strict=True):
            if failure is None and payload is not None:
                self._derivatives[inst_id] = payload
                self._last_derivative[inst_id] = time.monotonic()

    def _fetch_job(self, kind: str, inst_id: str, bar: str) \
            -> tuple[Any, Exception | None, float]:
        started = time.monotonic()
        if kind == "deriv":
            try:
                return self._fetch_derivative(inst_id), None, started
            except (OkxApiError, OSError, ValueError) as exc:
                return None, exc, started
        return self._fetch_with_retry(inst_id, bar)

    def _run_jobs(self, jobs: list[tuple[str, str, str]]) \
            -> list[tuple[Any, Exception | None, float]]:
        """Fetch one wave concurrently (single job stays inline to keep order)."""
        if len(jobs) == 1:
            return [self._fetch_job(*jobs[0])]
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            return list(pool.map(lambda job: self._fetch_job(*job), jobs))

    def _fetch_with_retry(self, inst_id: str, bar: str) \
            -> tuple[list[dict[str, Any]] | None, Exception | None, float]:
        """Fetch one (instrument, timeframe), retrying transient failures.

        A proxy hiccup must not leave a bar uncollected for a whole cycle, so
        retryable errors are retried with a short backoff. The outcome is
        reported back; bookkeeping happens on the collector thread.
        """
        attempts = max(1, self.max_retries)
        failure: Exception | None = None
        # The poll interval is measured between request starts: when a request
        # itself takes 0.4s, timing from completion would stretch a 1s feed to
        # 1.4s. The timestamp is taken once, before any retry attempt.
        started = time.monotonic()
        for attempt in range(attempts):
            try:
                return self._fetch_rows(inst_id, bar), None, started
            except (OkxApiError, OSError, ValueError) as exc:
                failure = exc
                retryable = getattr(exc, "retryable", isinstance(exc, OSError))
                if attempt + 1 < attempts and retryable:
                    self._sleep(self.retry_backoff * (attempt + 1))
                    continue
                break
        return None, failure, started

    def _record_failure(self, key: tuple[str, str], bar: str, inst_id: str,
                        exc: Exception, errors: list[str]) -> None:
        """Push a failing key back in the queue instead of starving the rest."""
        failures = self._failures.get(key, 0) + 1
        self._failures[key] = failures
        # Exponential backoff on the key itself: keep it marked as fetched from
        # "now - interval + delay" so it waits a little longer each failure
        # instead of jumping ahead of healthy keys.
        delay = min(60.0, self.retry_backoff * (2 ** min(failures, 5)))
        self._last_fetch[key] = time.monotonic() - (self.poll_interval(bar) - delay)
        errors.append(f"{inst_id} {bar}: {exc}")

    def run_once(self) -> dict[str, Any]:
        now = time.monotonic()
        due: list[tuple[tuple, str, str]] = []
        order = 0
        for inst_id in self.instruments:
            for bar in self.bars:
                key = (inst_id, bar)
                order += 1
                if self._due(key, now):
                    due.append((self._priority(key, now, order), inst_id, bar))
        due.sort(key=lambda item: item[0])

        # Choose the batch up front. Every timeframe gets at most an equal share
        # of the request budget, so a backlog in one cannot crowd out the others.
        per_bar_limit = max(1, self.max_requests_per_cycle // max(1, len(self.bars)))
        per_bar: dict[str, int] = {}
        batch: list[tuple[str, str]] = []
        for _, inst_id, bar in due:
            if len(batch) >= self.max_requests_per_cycle:
                break
            if per_bar.get(bar, 0) >= per_bar_limit:
                continue
            batch.append((inst_id, bar))
            per_bar[bar] = per_bar.get(bar, 0) + 1

        # The live feed (1m) gets its own wave at the start of every cycle. Mixing
        # it with slow timeframes put six proxied requests in flight at once, and
        # the extra latency showed up as an every-other-second dashboard.
        live = [(inst_id, bar) for inst_id, bar in batch if bar in LIVE_BARS]
        slow = [(inst_id, bar) for inst_id, bar in batch if bar not in LIVE_BARS]
        interval = max(1.0, self.interval)
        # Slow timeframes may only use what is left of the interval, so they can
        # never push the next live cycle out.
        live_deadline = now + interval * 0.8
        slow_deadline = now + max(0.1, min(self.cycle_budget_seconds, interval) - 0.1)
        written = 0
        errors: list[str] = []
        processed = 0
        fetched_bars: set[str] = set()

        index = 0
        while index < len(live):
            if index and time.monotonic() >= live_deadline:
                break
            wave = live[index:index + self.max_parallel]
            index += len(wave)
            step_processed, step_written = self._run_jobs_wave(wave, errors, fetched_bars)
            processed += step_processed
            written += step_written

        index = 0
        while index < len(slow):
            if time.monotonic() >= slow_deadline:
                break
            wave = slow[index:index + self.max_parallel]
            index += len(wave)
            step_processed, step_written = self._run_jobs_wave(wave, errors, fetched_bars)
            processed += step_processed
            written += step_written

        if time.monotonic() < slow_deadline:
            self._refresh_derivatives()
        self.last_run_at = utc_now()
        self.last_run_seconds = round(time.monotonic() - now, 3)
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug("cycle dur=%.2fs due=%d live=%d slow=%d processed=%d bars=%s",
                         self.last_run_seconds, len(due), len(live), len(slow),
                         processed, ",".join(sorted(fetched_bars)) or "-")
        self.last_written = written
        self.total_written += written
        if errors:
            self.last_error = errors[0]
            self.consecutive_failures += 1
            self.store.append("collection_errors", "features",
                              {"time": self.last_run_at, "error": "; ".join(errors[:3])})
        else:
            self.last_error = None
            self.consecutive_failures = 0
        return {"time": self.last_run_at, "processed": processed, "written": written,
                "due": len(due), "errors": errors}

    def run_forever(self) -> None:
        """Poll on a monotonic schedule so the interval means "every N seconds"."""
        next_run = time.monotonic()
        while True:
            try:
                self.run_once()
            except KeyboardInterrupt:
                raise
            except Exception as exc:  # noqa: BLE001 - keep collecting
                self.last_error = f"{type(exc).__name__}: {exc}"
                self.consecutive_failures += 1
            next_run += self.interval
            self._sleep(max(0.0, next_run - time.monotonic()))
