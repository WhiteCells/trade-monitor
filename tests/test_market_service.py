import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from trade.application.services.market_service import (
    MarketService,
    _beijing_day_start_ms,
)
from trade.infrastructure.config import AppConfig


def _candle(ts: int, close: float, *, confirm: int = 1) -> dict:
    return {"ts": ts, "open": close - 1, "high": close + 1, "low": close - 2,
            "close": close, "volume": 10.0, "volume_quote": 1000.0, "confirm": confirm}


@pytest.fixture()
def data_root(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    (root / "klines" / "live").mkdir(parents=True)
    (root / "features" / "latest").mkdir(parents=True)
    now = int(datetime.now(UTC).timestamp() * 1000)
    candles = [_candle(now - 3_600_000, 100.0), _candle(now, 110.0)]
    with (root / "klines" / "1H_BTC-USDT-SWAP.jsonl").open("w") as handle:
        for row in candles:
            handle.write(json.dumps(row) + "\n")
    (root / "klines" / "live" / "1H_BTC-USDT-SWAP.json").write_text(json.dumps(
        {"time": datetime.now(UTC).isoformat(), "data": [_candle(now + 3_600_000, 111.0, confirm=0)]}
    ))
    feature = {
        "time": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "inst_id": "BTC-USDT-SWAP", "bar": "1H", "price": 110.0, "rsi": 55.0,
        "macd": {"dif": 1.0, "dea": 0.5, "histogram": 0.5},
        "volume": {"value": 12.0, "sma": 10.0},
        "levels": {"nearest_support": 100.0, "nearest_resistance": 120.0,
                   "distance_to_support_pct": 10.0},
        "atr": {"value": 2.0}, "period_high": 120.0, "period_low": 90.0,
        "funding_rate": "0.0001", "long_short_ratio": "1.2",
    }
    (root / "features" / "latest" / "1H_BTC-USDT-SWAP.json").write_text(json.dumps(feature))
    return root


def _service(root: Path) -> MarketService:
    config = AppConfig.from_mapping({
        "market": {"instruments": ["BTC-USDT-SWAP"], "bars": ["1H"]},
        "data": {"root": str(root)},
    })
    return MarketService(config)


def test_overview_uses_latest_feature_and_candles(data_root: Path):
    overview = _service(data_root).overview()
    assert overview["summary"]["total"] == 1
    row = overview["instruments"][0]
    assert row["inst_id"] == "BTC-USDT-SWAP"
    assert row["price"] == 110.0
    # No bar exists 24h back, so the newest bar's own open is the anchor.
    assert row["change_24h_pct"] == pytest.approx(11.111, abs=0.01)
    assert row["rsi"] == 55.0
    assert row["atr_pct"] == pytest.approx(1.818, abs=0.01)
    assert row["funding_rate"] == pytest.approx(0.0001, abs=1e-9)
    assert row["stale"] is False


def test_candles_merge_the_forming_live_snapshot(data_root: Path):
    rows = _service(data_root).candles("BTC-USDT-SWAP", "1H", 10)
    assert len(rows) == 3
    assert rows[-1]["close"] == 111.0
    assert rows[-1]["confirm"] is False


def test_features_are_normalised(data_root: Path):
    payload = _service(data_root).features("btc-usdt-swap")
    row = payload["bars"][0]
    assert row["macd"] == {"macd": 1.0, "signal": 0.5, "histogram": 0.5}
    assert row["volume"]["ratio"] == 1.2
    assert row["bar"] == "1H"


def test_unknown_instrument_returns_none(data_root: Path):
    assert _service(data_root).instrument_summary("NOPE-USDT-SWAP") is None


def test_change_24h_uses_the_close_from_24_hours_ago(tmp_path: Path):
    root = tmp_path / "data"
    (root / "klines").mkdir(parents=True)
    now = int(datetime.now(UTC).timestamp() * 1000)
    hour = 3_600_000
    # 30 hourly bars; the baseline must be the one ~24h back, not bar[-25].
    rows = []
    for index in range(30):
        close = 100.0 + index
        rows.append({**_candle(now - (29 - index) * hour, close), "ts": now - (29 - index) * hour})
    with (root / "klines" / "1H_BTC-USDT-SWAP.jsonl").open("w") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")
    config = AppConfig.from_mapping({"market": {"instruments": ["BTC-USDT-SWAP"]},
                                     "data": {"root": str(root)}})
    row = MarketService(config).instrument_summary("BTC-USDT-SWAP")
    # Reference = open of the first bar inside the rolling 24h window.
    cutoff = rows[-1]["ts"] - 24 * hour
    window = [r for r in rows if r["ts"] > cutoff]
    reference = window[0]["open"]
    expected = round((rows[-1]["close"] / reference - 1) * 100, 3)
    assert row["change_24h_pct"] == expected



def test_beijing_day_start_is_utc_16_of_the_previous_day():
    # 2026-12-11 09:36 Beijing (01:36 UTC) -> day starts 2026-12-10 16:00 UTC.
    now = int(datetime(2026, 12, 11, 1, 36, tzinfo=UTC).timestamp() * 1000)
    expected = int(datetime(2026, 12, 10, 16, 0, tzinfo=UTC).timestamp() * 1000)
    assert _beijing_day_start_ms(now) == expected


def test_change_1d_uses_the_beijing_midnight_open(tmp_path: Path):
    """The reference is 00:00 Asia/Shanghai, not the exchange's UTC daily bar."""
    root = tmp_path / "data"
    (root / "klines").mkdir(parents=True)
    (root / "features" / "latest").mkdir(parents=True)
    hour = 3_600_000
    midnight = _beijing_day_start_ms(int(datetime.now(UTC).timestamp() * 1000))
    rows = [
        _candle(midnight - 2 * hour, 90.0),
        _candle(midnight - hour, 95.0),
        _candle(midnight, 100.0),          # open = 99.0 is the reference price
        _candle(midnight + hour, 104.0),
    ]
    with (root / "klines" / "1H_BTC-USDT-SWAP.jsonl").open("w") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")
    feature = {"time": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
               "inst_id": "BTC-USDT-SWAP", "bar": "1m", "price": 110.0, "rsi": 50.0}
    (root / "features" / "latest" / "1m_BTC-USDT-SWAP.json").write_text(json.dumps(feature))
    config = AppConfig.from_mapping({"market": {"instruments": ["BTC-USDT-SWAP"]},
                                     "data": {"root": str(root)}})
    row = MarketService(config).instrument_summary("BTC-USDT-SWAP")
    assert row["change_1d_pct"] == pytest.approx(round((110.0 / 99.0 - 1) * 100, 3), abs=0.01)


def test_change_1d_is_null_without_hourly_history(tmp_path: Path):
    root = tmp_path / "data"
    (root / "features" / "latest").mkdir(parents=True)
    feature = {"time": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
               "inst_id": "BTC-USDT-SWAP", "bar": "1m", "price": 110.0, "rsi": 50.0}
    (root / "features" / "latest" / "1m_BTC-USDT-SWAP.json").write_text(json.dumps(feature))
    config = AppConfig.from_mapping({"market": {"instruments": ["BTC-USDT-SWAP"]},
                                     "data": {"root": str(root)}})
    row = MarketService(config).instrument_summary("BTC-USDT-SWAP")
    assert row["change_1d_pct"] is None


def test_price_comes_from_the_live_forming_candle(tmp_path: Path):
    """The price column must tick every poll, not once per closed 1m candle."""
    root = tmp_path / "data"
    (root / "klines" / "live").mkdir(parents=True)
    (root / "features" / "latest").mkdir(parents=True)
    now = int(datetime.now(UTC).timestamp() * 1000)
    (root / "klines" / "1m_BTC-USDT-SWAP.jsonl").write_text(
        json.dumps(_candle(now - 60_000, 100.0)) + "\n")
    (root / "klines" / "live" / "1m_BTC-USDT-SWAP.json").write_text(json.dumps(
        {"time": datetime.now(UTC).isoformat(), "data": [_candle(now, 123.5, confirm=0)]}))
    feature = {"time": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
               "inst_id": "BTC-USDT-SWAP", "bar": "1m", "price": 100.0, "rsi": 50.0}
    (root / "features" / "latest" / "1m_BTC-USDT-SWAP.json").write_text(json.dumps(feature))
    config = AppConfig.from_mapping({"market": {"instruments": ["BTC-USDT-SWAP"]},
                                     "data": {"root": str(root)}})
    row = MarketService(config).instrument_summary("BTC-USDT-SWAP")
    assert row["price"] == 123.5
