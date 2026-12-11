"""Pure-Python technical indicators used by the collector.

The functions return complete series with ``None`` before enough observations
are available.  This avoids silently treating a short warm-up window as a real
signal and keeps the calculation independent of a dataframe package.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

NumberSeries = Sequence[float]


def sma(values: NumberSeries, period: int) -> list[float | None]:
    if period <= 0:
        raise ValueError("period must be positive")
    output: list[float | None] = [None] * len(values)
    running = 0.0
    for index, value in enumerate(values):
        running += value
        if index >= period:
            running -= values[index - period]
        if index >= period - 1:
            output[index] = running / period
    return output


def ema(values: NumberSeries, period: int) -> list[float | None]:
    if period <= 0:
        raise ValueError("period must be positive")
    output: list[float | None] = [None] * len(values)
    if len(values) < period:
        return output
    previous = sum(values[:period]) / period
    output[period - 1] = previous
    alpha = 2.0 / (period + 1)
    for index in range(period, len(values)):
        previous = (values[index] - previous) * alpha + previous
        output[index] = previous
    return output


def macd(values: NumberSeries, fast: int = 12, slow: int = 26, signal_period: int = 9) -> dict[str, list[float | None]]:
    fast_series = ema(values, fast)
    slow_series = ema(values, slow)
    line: list[float | None] = [
        (fast_series[i] - slow_series[i]) if fast_series[i] is not None and slow_series[i] is not None else None
        for i in range(len(values))
    ]
    valid = [value for value in line if value is not None]
    signal_valid = ema(valid, signal_period)
    signal: list[float | None] = [None] * len(line)
    valid_index = 0
    for index, value in enumerate(line):
        if value is not None:
            signal[index] = signal_valid[valid_index]
            valid_index += 1
    histogram = [
        (line[i] - signal[i]) if line[i] is not None and signal[i] is not None else None
        for i in range(len(values))
    ]
    return {"dif": line, "dea": signal, "histogram": histogram}


def kdj(candles: Sequence[dict[str, Any]], period: int = 9) -> dict[str, list[float | None]]:
    if period <= 0:
        raise ValueError("period must be positive")
    k: list[float | None] = [None] * len(candles)
    d: list[float | None] = [None] * len(candles)
    j: list[float | None] = [None] * len(candles)
    previous_k = previous_d = 50.0
    for index in range(period - 1, len(candles)):
        window = candles[index - period + 1:index + 1]
        highest = max(float(row["high"]) for row in window)
        lowest = min(float(row["low"]) for row in window)
        close = float(candles[index]["close"])
        rsv = 50.0 if highest == lowest else (close - lowest) / (highest - lowest) * 100.0
        previous_k = 2.0 / 3.0 * previous_k + rsv / 3.0
        previous_d = 2.0 / 3.0 * previous_d + previous_k / 3.0
        k[index], d[index], j[index] = previous_k, previous_d, 3.0 * previous_k - 2.0 * previous_d
    return {"k": k, "d": d, "j": j}


def rsi(values: NumberSeries, period: int = 14) -> list[float | None]:
    if period <= 0:
        raise ValueError("period must be positive")
    output: list[float | None] = [None] * len(values)
    if len(values) <= period:
        return output
    gains = [max(values[i] - values[i - 1], 0.0) for i in range(1, len(values))]
    losses = [max(values[i - 1] - values[i], 0.0) for i in range(1, len(values))]
    average_gain = sum(gains[:period]) / period
    average_loss = sum(losses[:period]) / period

    def value() -> float:
        if average_loss == 0:
            return 100.0 if average_gain > 0 else 50.0
        return 100.0 - 100.0 / (1.0 + average_gain / average_loss)

    output[period] = value()
    for index in range(period, len(gains)):
        average_gain = (average_gain * (period - 1) + gains[index]) / period
        average_loss = (average_loss * (period - 1) + losses[index]) / period
        output[index + 1] = value()
    return output


def volume(candles: Sequence[dict[str, Any]], period: int = 20) -> dict[str, list[float | None]]:
    values = [float(row["volume"]) for row in candles]
    moving = sma(values, period)
    change: list[float | None] = [None] * len(values)
    obv: list[float | None] = [None] * len(values)
    running_obv = 0.0
    for index, value in enumerate(values):
        if index:
            previous_close = float(candles[index - 1]["close"])
            current_close = float(candles[index]["close"])
            if current_close > previous_close:
                running_obv += value
            elif current_close < previous_close:
                running_obv -= value
            if values[index - 1] != 0:
                change[index] = (value - values[index - 1]) / values[index - 1] * 100.0
        obv[index] = running_obv
    return {"value": values, "sma": moving, "change_pct": change, "obv": obv}


def wilder_average(values: Sequence[float], period: int) -> list[float | None]:
    """Wilder's moving average, seeded with the first ``period`` values."""
    if period <= 0:
        raise ValueError("period must be positive")
    output: list[float | None] = [None] * len(values)
    if len(values) < period:
        return output
    previous = sum(values[:period]) / period
    output[period - 1] = previous
    for index in range(period, len(values)):
        previous = ((previous * (period - 1)) + values[index]) / period
        output[index] = previous
    return output


def atr(candles: Sequence[dict[str, Any]], period: int = 14) -> list[float | None]:
    """Average True Range using Wilder smoothing."""
    if period <= 0:
        raise ValueError("period must be positive")
    ranges: list[float] = []
    for index, candle in enumerate(candles):
        high, low = float(candle["high"]), float(candle["low"])
        if index == 0:
            ranges.append(high - low)
        else:
            previous_close = float(candles[index - 1]["close"])
            ranges.append(max(high - low, abs(high - previous_close), abs(low - previous_close)))
    return wilder_average(ranges, period)


def dmi(candles: Sequence[dict[str, Any]], period: int = 14) -> dict[str, list[float | None]]:
    """Wilder's +DI/-DI, which add direction to ADX trend strength."""
    if period <= 0:
        raise ValueError("period must be positive")
    true_ranges: list[float] = []
    plus_moves = [0.0] * len(candles)
    minus_moves = [0.0] * len(candles)
    for index, candle in enumerate(candles):
        high, low = float(candle["high"]), float(candle["low"])
        if index == 0:
            true_ranges.append(high - low)
            continue
        previous = candles[index - 1]
        previous_high, previous_low = float(previous["high"]), float(previous["low"])
        previous_close = float(previous["close"])
        true_ranges.append(max(high - low, abs(high - previous_close), abs(low - previous_close)))
        upward = high - previous_high
        downward = previous_low - low
        if upward > downward and upward > 0:
            plus_moves[index] = upward
        elif downward > upward and downward > 0:
            minus_moves[index] = downward

    smooth_tr = wilder_average(true_ranges, period)
    smooth_plus = wilder_average(plus_moves, period)
    smooth_minus = wilder_average(minus_moves, period)
    plus_di: list[float | None] = [None] * len(candles)
    minus_di: list[float | None] = [None] * len(candles)
    for index, tr_value in enumerate(smooth_tr):
        plus_value, minus_value = smooth_plus[index], smooth_minus[index]
        if tr_value is None or plus_value is None or minus_value is None:
            continue
        if tr_value == 0:
            plus_di[index] = minus_di[index] = 0.0
            continue
        plus_di[index] = plus_value / tr_value * 100.0
        minus_di[index] = minus_value / tr_value * 100.0
    return {"plus_di": plus_di, "minus_di": minus_di}


def adx(candles: Sequence[dict[str, Any]], period: int = 14) -> list[float | None]:
    """Average Directional Index using Wilder-smoothed directional movement."""
    directional = dmi(candles, period)
    dx: list[float | None] = [None] * len(candles)
    for index, plus_di in enumerate(directional["plus_di"]):
        minus_di = directional["minus_di"][index]
        if plus_di is None or minus_di is None:
            continue
        denominator = plus_di + minus_di
        dx[index] = abs(plus_di - minus_di) / denominator * 100.0 if denominator else 0.0

    valid = [value for value in dx if value is not None]
    smoothed_valid = wilder_average([float(value) for value in valid], period)
    output: list[float | None] = [None] * len(candles)
    valid_index = 0
    for index, value in enumerate(dx):
        if value is not None:
            output[index] = smoothed_valid[valid_index]
            valid_index += 1
    return output


def vwap(candles: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Window VWAP using quote/base turnover where available, otherwise candles."""
    base_volume = sum(float(row.get("volume_currency", 0.0)) for row in candles)
    quote_volume = sum(float(row.get("volume_quote", 0.0)) for row in candles)
    complete_turnover = all(
        float(row.get("volume", 0)) == 0
        or (float(row.get("volume_currency", 0)) > 0 and float(row.get("volume_quote", 0)) > 0)
        for row in candles
    )
    if complete_turnover and base_volume > 0 and quote_volume > 0:
        return {
            "value": quote_volume / base_volume,
            "volume": base_volume,
            "quote_volume": quote_volume,
            "candle_count": len(candles),
            "scope": "available_candle_window",
            "method": "quote_turnover_divided_by_base_volume",
        }
    total_volume = 0.0
    total_price_volume = 0.0
    for candle in candles:
        high, low, close = (float(candle[key]) for key in ("high", "low", "close"))
        candle_volume = float(candle["volume"])
        typical_price = (high + low + close) / 3.0
        total_volume += candle_volume
        total_price_volume += typical_price * candle_volume
    return {
        "value": total_price_volume / total_volume if total_volume else None,
        "volume": total_volume,
        "candle_count": len(candles),
        "scope": "available_candle_window",
        "method": "typical_price_times_candle_volume_estimate",
    }


def volume_profile(candles: Sequence[dict[str, Any]], bins: int = 24) -> dict[str, Any]:
    """Approximate a volume profile by assigning each candle to its typical-price bin."""
    if bins <= 0:
        raise ValueError("bins must be positive")
    if not candles:
        return {"bins": [], "poc": None, "method": "typical_price_bucket_estimate"}
    use_quote = all(float(c.get("volume", 0)) == 0 or float(c.get("volume_quote", 0)) > 0 for c in candles)
    weight_key = "volume_quote" if use_quote else "volume"
    lows = [float(candle["low"]) for candle in candles]
    highs = [float(candle["high"]) for candle in candles]
    low, high = min(lows), max(highs)
    if high == low:
        return {
            "bins": [{"low": low, "high": high,
                      "volume": sum(float(c.get(weight_key, 0.0)) for c in candles)}],
            "poc": low,
            "method": "typical_price_bucket_estimate",
        }
    width = (high - low) / bins
    volumes = [0.0] * bins
    for candle in candles:
        typical_price = (float(candle["high"]) + float(candle["low"]) + float(candle["close"])) / 3.0
        index = min(bins - 1, max(0, int((typical_price - low) / width)))
        volumes[index] += float(candle.get(weight_key, 0.0))
    rows = [
        {"low": low + index * width, "high": low + (index + 1) * width, "volume": amount}
        for index, amount in enumerate(volumes)
    ]
    poc_index = max(range(bins), key=volumes.__getitem__)
    return {
        "bins": rows,
        "poc": (rows[poc_index]["low"] + rows[poc_index]["high"]) / 2.0,
        "method": f"typical_price_{weight_key}_bucket_estimate",
    }


def _latest(series: Sequence[float | None]) -> float | None:
    for item in reversed(series):
        if item is not None:
            return float(item)
    return None


def calculate_snapshot(candles: Sequence[dict[str, Any]], ma_periods: Iterable[int] = (5, 10, 20)) -> dict[str, Any]:
    """Calculate the latest values for all requested indicators."""
    closes = [float(row["close"]) for row in candles]
    ma_series = {str(period): sma(closes, period) for period in ma_periods}
    macd_series = macd(closes)
    kdj_series = kdj(candles)
    volume_series = volume(candles)
    rsi_series = rsi(closes)
    adx_series = adx(candles)
    adx_current = _latest(adx_series)
    adx_previous = adx_series[-4] if len(adx_series) >= 4 else None
    return {
        "ma": {period: _latest(series) for period, series in ma_series.items()},
        "macd": {name: _latest(series) for name, series in macd_series.items()},
        "kdj": {name: _latest(series) for name, series in kdj_series.items()},
        "volume": {name: _latest(series) for name, series in volume_series.items()},
        "rsi": _latest(rsi_series),
        "atr": {"period": 14, "value": _latest(atr(candles))},
        "adx": {"period": 14, "value": adx_current,
                "change_3": adx_current - adx_previous if adx_current is not None and adx_previous is not None else None},
        "dmi": {name: _latest(series) for name, series in dmi(candles).items()},
        "vwap": vwap(candles),
        "volume_profile": volume_profile(candles),
    }
