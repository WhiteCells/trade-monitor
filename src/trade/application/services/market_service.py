"""Read-only market data queries for the HTTP API and the dashboard.

The service is deliberately independent of the exchange SDK: it reads the
append-only files written by the collector and never mutates them. That keeps
API latency predictable and lets the dashboard work while the exchange is
unreachable.
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import Any

from trade.application.services.data_health import inspect_instrument, read_candles
from trade.infrastructure.config import AppConfig
from trade.infrastructure.storage import valid_candle

BAR_SECONDS = {
    "1m": 60, "3m": 180, "5m": 300, "15m": 900, "30m": 1800,
    "1H": 3600, "2H": 7200, "4H": 14400, "6H": 21600, "12H": 43200,
    "1D": 86400, "1W": 604800, "1M": 2592000, "1Y": 31536000,
}
FEATURE_ORDER = ("1m", "3m", "5m", "15m", "30m", "1H", "2H", "4H", "6H", "12H", "1D", "1W", "1M", "1Y")


_DAY_MS = 86_400_000
_BEIJING_OFFSET_MS = 8 * 3_600_000


def _beijing_day_start_ms(now_ms: int) -> int:
    """Epoch ms of 00:00 Asia/Shanghai (UTC+8, no DST) for the day of *now_ms*."""
    return (now_ms + _BEIJING_OFFSET_MS) // _DAY_MS * _DAY_MS - _BEIJING_OFFSET_MS


def _price_at_hour_open(hourly: list[dict[str, Any]], midnight_ms: int) -> float | None:
    """Price at the Beijing day boundary, taken from the 1H candles.

    The candle starting exactly at the boundary contributes its open (stable
    even while it is still forming); otherwise the close of the last candle
    before the boundary is the closest available price.
    """
    before = [row for row in hourly if int(row.get("ts") or 0) <= midnight_ms]
    if not before:
        return None
    last = before[-1]
    if int(last.get("ts") or 0) == midnight_ms:
        return _finite(last.get("open"))
    return _finite(last.get("close"))


def _iso(value: float | int | datetime | str | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, datetime):
        moment = value
    else:
        number = float(value)
        if number > 1e11:
            number /= 1000
        moment = datetime.fromtimestamp(number, tz=UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


class MarketService:
    """Consistent, cached view over one local market-data directory."""

    def __init__(self, config: AppConfig, *, cache_seconds: float = 1.0,
                 health_cache_seconds: float = 60.0,
                 clock: Any = time.monotonic):
        self.config = config
        self.root = Path(config.data.root)
        self._clock = clock
        self._cache_seconds = max(0.0, cache_seconds)
        self._health_cache_seconds = max(0.0, health_cache_seconds)
        self._lock = RLock()
        self._features_at = 0.0
        self._features_loaded = False
        self._features: dict[str, list[dict[str, Any]]] = {}
        self._health_at = 0.0
        self._health_loaded = False
        self._health: dict[str, Any] | None = None
        self._health_bars: tuple[str, ...] = ()

    def reset_caches(self, config: AppConfig | None = None) -> None:
        """Drop cached views after the collection plan changes."""
        with self._lock:
            if config is not None:
                self.config = config
                self.root = Path(config.data.root)
            self._features_loaded = False
            self._health_loaded = False

    # ------------------------------------------------------------- discovery
    def instruments(self) -> tuple[str, ...]:
        """Configured universe first, then locally collected instruments.

        A non-empty `market.instruments` is an explicit operator choice and is
        returned verbatim; the admin page relies on this to hide instruments it
        no longer collects.
        """
        configured = self.config.instrument_universe()
        if self.config.market.instruments:
            return configured
        discovered = {
            path.stem.split("_", 1)[1]
            for path in (self.root / "features" / "latest").glob("*.json")
            if "_" in path.stem
        }
        for path in (self.root / "klines").glob("4H_*.jsonl"):
            discovered.add(path.stem.split("_", 1)[1])
        # Configured instruments come first, then anything collected locally.
        ordered = list(configured)
        ordered.extend(sorted(discovered - set(ordered)))
        return tuple(dict.fromkeys(item for item in ordered if item))

    def _feature_map(self) -> dict[str, list[dict[str, Any]]]:
        now = self._clock()
        with self._lock:
            if self._features_loaded and now - self._features_at < self._cache_seconds:
                return self._features
            grouped: dict[str, list[dict[str, Any]]] = {}
            folder = self.root / "features" / "latest"
            for path in sorted(folder.glob("*.json")):
                try:
                    row = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if not isinstance(row, dict) or not row.get("inst_id") or not row.get("bar"):
                    continue
                grouped.setdefault(str(row["inst_id"]), []).append(row)
            order = {bar: index for index, bar in enumerate(FEATURE_ORDER)}
            for rows in grouped.values():
                rows.sort(key=lambda item: order.get(str(item.get("bar")), 99))
            self._features = grouped
            self._features_loaded = True
            self._features_at = now
            return grouped

    def _live_snapshot(self, inst_id: str, bar: str = "1m") -> tuple[float | None, str | None]:
        """Newest forming candle from the small live snapshot file.

        Reading it is cheap (a few KB) unlike scanning the full kline file, and
        the collector rewrites it on every cycle, so it is the freshest price.
        """
        path = self.root / "klines" / "live" / f"{bar}_{inst_id}.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None, None
        rows = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            return None, None
        price = None
        for raw in reversed(rows):
            candle = valid_candle(raw)
            if candle is not None:
                price = float(candle["close"])
                break
        stamp = payload.get("time") if isinstance(payload.get("time"), str) else None
        return price, stamp

    def _pick(self, rows: Iterable[dict[str, Any]], bar: str) -> dict[str, Any] | None:
        return next((row for row in rows if row.get("bar") == bar), None)

    def _candles(self, inst_id: str, bar: str, limit: int = 300) -> list[dict[str, Any]]:
        rows, _ = read_candles(self.root / "klines" / f"{bar}_{inst_id}.jsonl")
        live_path = self.root / "klines" / "live" / f"{bar}_{inst_id}.json"
        if live_path.exists():
            try:
                payload = json.loads(live_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                payload = {}
            for raw in payload.get("data", []) if isinstance(payload, dict) else []:
                candle = valid_candle(raw)
                if candle is not None and (not rows or candle["ts"] >= rows[-1]["ts"]):
                    rows.append(candle)
        # The newest live snapshot contains the still-forming candle. It must
        # not overwrite the stored close of an already confirmed bar, otherwise
        # 24h change and levels drift with the last trade price.
        merged: dict[int, dict[str, Any]] = {}
        for row in rows:
            ts = int(row["ts"])
            previous = merged.get(ts)
            if previous is None or int(previous.get("confirm", 1)) == 0:
                merged[ts] = row
        ordered = [merged[ts] for ts in sorted(merged)]
        return ordered[-limit:]

    # --------------------------------------------------------------- summary
    def _summary(self, inst_id: str, features: list[dict[str, Any]]) -> dict[str, Any]:
        one_hour = self._pick(features, "1H")
        one_minute = self._pick(features, "1m")
        anchor = one_hour or one_minute or (features[0] if features else None)
        # Indicators are computed from *closed* candles on purpose, so their
        # price is the last minute's close and the dashboard would sit still for
        # up to a minute. The displayed price must be the forming candle's live
        # close instead; 24h and daily change reuse it below.
        live_price, live_time = self._live_snapshot(inst_id)
        price = live_price if live_price is not None else _finite((one_minute or anchor or {}).get("price"))

        change = high = low = volume = None
        # 24h statistics use the same rolling window as the exchange: every
        # bar that started after (latest bar start - 24h). High/low from that
        # window match OKX exactly, and the reference price is the window's
        # first open: the price 24 hours ago.
        hourly = self._candles(inst_id, "1H", 27)
        if len(hourly) >= 2:
            latest_ts = int(hourly[-1]["ts"])
            cutoff = latest_ts - 24 * 3_600_000
            window = [row for row in hourly if int(row["ts"]) > cutoff] or hourly[-24:]
            reference = float(window[0].get("open") or window[0]["close"])
            latest = price if price is not None else float(window[-1]["close"])
            if reference:
                change = round((latest / reference - 1) * 100, 3)
            high = max(float(row["high"]) for row in window)
            low = min(float(row["low"]) for row in window)
            volume = sum(float(row.get("volume_quote") or 0.0) for row in window) or None
        if change is None:
            for bar, window in (("4H", 6), ("1D", 2)):
                candles = self._candles(inst_id, bar, window + 1)
                if len(candles) >= 2:
                    closes = [float(row["close"]) for row in candles]
                    start = closes[-min(len(closes), window + 1)]
                    if start:
                        change = round((closes[-1] / start - 1) * 100, 3)
                    recent = candles[-window:]
                    high = max(float(row["high"]) for row in recent)
                    low = min(float(row["low"]) for row in recent)
                    volume = sum(float(row.get("volume_quote") or 0.0) for row in recent) or None
                    break

        # Daily change is quoted on the Beijing calendar day, not on OKX's UTC
        # daily bar: the reference is the open of the 1H candle that starts at
        # 00:00 Asia/Shanghai (16:00 UTC the previous day). The exchange's 1D
        # candle would roll over at 08:00 Beijing time and surprise operators.
        daily_change = None
        if hourly:
            midnight = _beijing_day_start_ms(int(datetime.now(UTC).timestamp() * 1000))
            reference = _price_at_hour_open(hourly, midnight)
            if reference and price is not None:
                daily_change = round((price / reference - 1) * 100, 3)

        # Prefer the 1m snapshot timestamp: it is rewritten every cycle, so the
        # dashboard shows how fresh the feed is rather than when the 1H bar closed.
        updated = live_time or (one_minute or anchor or {}).get("time")
        updated_at = _iso(updated)
        freshness = None
        if updated_at:
            try:
                moment = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
                freshness = max(0.0, (datetime.now(UTC) - moment).total_seconds())
            except ValueError:
                freshness = None
        # The 1m feed refreshes every few seconds; allow three minutes before a
        # row is called stale, and use the same rule for every timeframe mix.
        stale = freshness is None or freshness > 180.0

        # ATR% is a short-horizon volatility gauge on the dashboard: use the
        # live 1m ATR when available and fall back to 1H.
        atr_raw = (one_minute or {}).get("atr")
        atr_value = _finite(atr_raw.get("value") if isinstance(atr_raw, dict) else atr_raw)
        if not atr_value:
            fallback_atr = (one_hour or {}).get("atr")
            atr_value = _finite(fallback_atr.get("value") if isinstance(fallback_atr, dict) else fallback_atr)
        return {
            "inst_id": inst_id,
            "price": price,
            "change_24h_pct": change,
            "change_1d_pct": daily_change,
            "high_24h": high,
            "low_24h": low,
            "volume_24h": volume,
            # Prefer the live 1m indicators; 1H carries the structural view.
            "rsi": _finite((one_minute or one_hour or {}).get("rsi")),
            "atr_pct": round(atr_value / price * 100, 3) if atr_value and price else None,
            # Instrument-level funding rate (decimal per 8h), same for every bar.
            "funding_rate": _finite((one_minute or anchor or {}).get("funding_rate")),
            "updated_at": updated_at,
            "freshness_seconds": round(freshness, 1) if freshness is not None else None,
            "stale": stale,
        }

    def overview(self) -> dict[str, Any]:
        features = self._feature_map()
        instruments = [self._summary(inst, features.get(inst, []))
                       for inst in self.instruments()]
        stale = sum(int(bool(row["stale"])) for row in instruments)
        return {
            "generated_at": _iso(datetime.now(UTC)),
            "instruments": instruments,
            "summary": {"total": len(instruments), "stale": stale},
        }

    def instrument_summary(self, inst_id: str) -> dict[str, Any] | None:
        normalized = inst_id.upper()
        features = self._feature_map().get(normalized, [])
        if not features and not (self.root / "klines" / f"1H_{normalized}.jsonl").exists():
            return None
        return self._summary(normalized, features)

    # -------------------------------------------------------------- timeframes
    def candles(self, inst_id: str, bar: str = "1H", limit: int = 300) -> list[dict[str, Any]]:
        if bar not in BAR_SECONDS:
            raise ValueError(f"unsupported bar: {bar}")
        limit = max(1, min(int(limit), 1500))
        return [
            {
                "ts": int(row["ts"]),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": float(row["volume"]),
                "confirm": bool(int(row.get("confirm", 1))),
            }
            for row in self._candles(inst_id, bar, limit)
        ]

    def features(self, inst_id: str) -> dict[str, Any]:
        rows = self._feature_map().get(inst_id.upper(), [])
        return {
            "inst_id": inst_id.upper(),
            "updated_at": _iso(rows[0].get("time")) if rows else None,
            "bars": [
                {
                    "bar": row.get("bar"),
                    "price": _finite(row.get("price")),
                    "rsi": _finite(row.get("rsi")),
                    "macd": {
                        "macd": _finite((row.get("macd") or {}).get("dif")),
                        "signal": _finite((row.get("macd") or {}).get("dea")),
                        "histogram": _finite((row.get("macd") or {}).get("histogram")),
                    },
                    "volume": {
                        "value": _finite((row.get("volume") or {}).get("value")),
                        "sma": _finite((row.get("volume") or {}).get("sma")),
                        "ratio": (
                            round(float(row["volume"]["value"]) / float(row["volume"]["sma"]), 3)
                            if (row.get("volume") or {}).get("sma") else None
                        ),
                    },
                    "levels": row.get("levels") or {},
                    "atr": _finite((row.get("atr") or {}).get("value")),
                    "period_high": _finite(row.get("period_high")),
                    "period_low": _finite(row.get("period_low")),
                    "funding_rate": _finite(row.get("funding_rate")),
                    "long_short_ratio": _finite(row.get("long_short_ratio")),
                }
                for row in rows
            ],
        }

    def latest_features(self, bar: str = "1m") -> dict[str, Any]:
        now = datetime.now(UTC)
        rows = []
        for inst_id, features in sorted(self._feature_map().items()):
            row = self._pick(features, bar)
            if not row:
                continue
            levels = row.get("levels") or {}
            rows.append({
                "inst_id": inst_id,
                "bar": bar,
                "price": _finite(row.get("price")),
                "rsi": _finite(row.get("rsi")),
                "macd_histogram": _finite((row.get("macd") or {}).get("histogram")),
                "volume_ratio": (
                    round(float(row["volume"]["value"]) / float(row["volume"]["sma"]), 3)
                    if (row.get("volume") or {}).get("sma") else None
                ),
                "nearest_support": _finite(levels.get("nearest_support")),
                "distance_to_support_pct": _finite(levels.get("distance_to_support_pct")),
                "nearest_resistance": _finite(levels.get("nearest_resistance")),
                "period_high": _finite(row.get("period_high")),
                "period_low": _finite(row.get("period_low")),
                "funding_rate": _finite(row.get("funding_rate")),
                "long_short_ratio": _finite(row.get("long_short_ratio")),
            })
        return {"bar": bar, "generated_at": _iso(now), "rows": rows}

    # ----------------------------------------------------------------- health
    def data_health(self, bars: Iterable[str] | None = None) -> dict[str, Any]:
        selected_bars = tuple(bars or self.config.market.bars)
        now = self._clock()
        with self._lock:
            if (self._health_loaded and now - self._health_at < self._health_cache_seconds
                    and self._health_bars == selected_bars):
                return self._health or {}
            items = []
            errors: list[str] = []
            for inst_id in self.instruments():
                try:
                    report = inspect_instrument(self.root, inst_id, selected_bars)
                except (OSError, ValueError) as exc:
                    errors.append(f"{inst_id}: {exc}")
                    continue
                for bar, row in report["bars"].items():
                    last = row.get("last_closed")
                    lag = row.get("candle_age_seconds")
                    items.append({
                        "inst_id": inst_id,
                        "bar": bar,
                        "rows": int(row.get("candles") or 0),
                        "last_ts": last,
                        "lag_seconds": lag,
                        "gaps": int(row.get("gaps") or 0),
                        "ok": not row.get("issues"),
                        "issues": row.get("issues") or [],
                    })
            payload = {
                "generated_at": _iso(datetime.now(UTC)),
                "root": str(self.root),
                "ok": bool(items) and not errors and all(item["ok"] for item in items),
                "instruments": items,
                "errors": errors,
            }
            self._health = payload
            self._health_loaded = True
            self._health_bars = selected_bars
            self._health_at = now
            return payload
