import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from trade.infrastructure.config import AppConfig
from trade.interfaces.api.app import create_app


@pytest.fixture()
def client(tmp_path: Path):
    root = tmp_path / "data"
    (root / "klines" / "live").mkdir(parents=True)
    (root / "features" / "latest").mkdir(parents=True)
    now = int(datetime.now(UTC).timestamp() * 1000)
    candle = {"ts": now, "open": 100, "high": 112, "low": 99, "close": 110,
              "volume": 10, "volume_quote": 1000, "confirm": 1}
    (root / "klines" / "1H_BTC-USDT-SWAP.jsonl").write_text(json.dumps(candle) + "\n")
    feature = {
        "time": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "inst_id": "BTC-USDT-SWAP", "bar": "1H", "price": 110,
        "rsi": 55, "macd": {"dif": 1, "dea": 0.5, "histogram": 0.5},
        "volume": {"value": 12, "sma": 10},
        "levels": {"nearest_support": 100, "nearest_resistance": 120,
                   "distance_to_support_pct": 10},
        "atr": {"value": 2}, "period_high": 120, "period_low": 90,
    }
    (root / "features" / "latest" / "1H_BTC-USDT-SWAP.json").write_text(json.dumps(feature))

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "assets" / "app.js").write_text("console.log('ok')")
    (dist / "index.html").write_text("<!doctype html><div id=root></div>")

    config = AppConfig.from_mapping({
        "okx": {"api_key": "secret-key", "secret_key": "secret", "passphrase": "secret"},
        "market": {"instruments": ["BTC-USDT-SWAP"], "bars": ["1H"]},
        "data": {"root": str(root)},
        "logs": {"root": str(tmp_path / "logs")},
    })
    app = create_app(config, start_collector=False, static_dir=dist)
    with TestClient(app) as test_client:
        yield test_client


def test_health_and_security_headers(client: TestClient):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Request-ID"]


def test_config_excludes_secrets_and_runtime_locations(client: TestClient):
    payload = client.get("/api/v1/config").json()
    rendered = json.dumps(payload)
    assert "secret-key" not in rendered
    assert "secret" not in rendered
    assert "okx" not in payload
    assert "logs" not in payload
    assert "server" not in payload
    assert "root" not in rendered
    assert "source_path" not in rendered
    status = client.get("/api/v1/system/status").json()
    assert "config_path" not in status
    assert "data_root" not in status
    assert "root" not in status["collector"]


def test_overview_and_collector_status(client: TestClient):
    payload = client.get("/api/v1/market/overview").json()
    assert payload["summary"]["total"] == 1
    assert payload["instruments"][0]["price"] == 110.0
    assert payload["collector"]["enabled"] is False


def test_candles_and_features(client: TestClient):
    candles = client.get("/api/v1/market/instruments/BTC-USDT-SWAP/candles?bar=1H&limit=10")
    assert candles.status_code == 200
    assert candles.json()["candles"][0]["close"] == 110.0
    features = client.get("/api/v1/market/instruments/BTC-USDT-SWAP/features")
    assert features.status_code == 200
    assert features.json()["bars"][0]["rsi"] == 55.0


def test_unknown_instrument_and_bar(client: TestClient):
    assert client.get("/api/v1/market/instruments/NOPE-USDT-SWAP/candles").status_code == 404
    assert client.get("/api/v1/market/instruments/NOPE/candles").status_code == 422
    assert client.get("/api/v1/market/instruments/BTC-USDT-SWAP/candles?bar=7m").status_code == 422


def test_data_health_does_not_expose_storage_locations(client: TestClient):
    response = client.get("/api/v1/data/health")
    assert response.status_code == 200
    payload = response.json()
    assert "root" not in payload
    assert all("file" not in item for item in payload["instruments"])


def test_account_requires_credentials(tmp_path: Path):
    config = AppConfig.from_mapping({"data": {"root": str(tmp_path)},
                                     "server": {"admin_token": "account-secret"}})
    app = create_app(config, start_collector=False, static_dir=tmp_path / "missing")
    with TestClient(app) as test_client:
        response = test_client.get(
            "/api/v1/account/summary",
            headers={"Authorization": "Bearer account-secret"},
        )
        assert response.status_code == 503
        assert "credentials" in response.json()["detail"]


def test_account_endpoints_require_admin_token(tmp_path: Path):
    config = AppConfig.from_mapping({
        "okx": {"api_key": "key", "secret_key": "secret", "passphrase": "pass"},
        "data": {"root": str(tmp_path)},
    })
    app = create_app(config, start_collector=False, static_dir=tmp_path / "missing")
    with TestClient(app) as test_client:
        for path in ("/api/v1/account/summary", "/api/v1/account/orders"):
            response = test_client.get(path)
            assert response.status_code == 503
            assert "admin_token" not in response.json()["detail"]


def test_spa_fallback_and_api_404(client: TestClient):
    page = client.get("/markets/BTC-USDT-SWAP")
    assert page.status_code == 200
    assert "<div id=root>" in page.text
    assert client.get("/api/v1/unknown").status_code == 404
    outside = Path(client.app.state.config.data.root).parent / "secret.txt"
    outside.write_text("TOP SECRET")
    blocked = client.get("/%2e%2e/secret.txt")
    assert "TOP SECRET" not in blocked.text
    asset = client.get("/assets/app.js")
    assert asset.status_code == 200
    assert "immutable" in asset.headers["Cache-Control"]


def test_entry_html_never_uses_stale_cache(client: TestClient):
    # /index.html 以前会绕过 fallback 分支而没有 Cache-Control，刷新后可能
    # 命中旧入口页，继续加载旧资源。入口 HTML 的所有路径都必须协商缓存。
    for path in ("/", "/index.html", "/markets/BTC-USDT-SWAP"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-cache"


def test_openapi_documents_the_contract(client: TestClient):
    schema = client.get("/openapi.json").json()
    assert "/api/v1/market/overview" in schema["paths"]
    assert "/api/v1/data/health" in schema["paths"]
