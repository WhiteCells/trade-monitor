"""Admin settings: validation, persistence, auth and hot reload."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from trade.application.services.collector_manager import CollectorManager
from trade.application.services.market_service import MarketService
from trade.application.services.settings_service import SettingsError, SettingsService
from trade.infrastructure.config import AppConfig, read_runtime_overrides, set_runtime_override_path
from trade.interfaces.api.app import create_app
from trade.interfaces.api.routers.system import configuration
from trade.interfaces.api.schemas import ConfigResponse, SettingsResponse, SettingsUpdate


@pytest.fixture()
def workspace(tmp_path: Path):
    override = tmp_path / "runtime.toml"
    set_runtime_override_path(override)
    try:
        yield tmp_path, override
    finally:
        set_runtime_override_path(None)


def _config(root: Path, **server) -> AppConfig:
    return AppConfig.from_mapping({
        "market": {"instruments": ["BTC-USDT-SWAP"],
                   "bars": ["1m", "1H"], "candle_limit": 120},
        "data": {"root": str(root / "data"), "interval_seconds": 3},
        "logs": {"root": str(root / "logs")},
        "server": server or {},
    })


def _client(config: AppConfig, root: Path) -> TestClient:
    app = create_app(config, start_collector=False, static_dir=root / "dist")
    return TestClient(app)


def test_read_settings_lists_bars_and_defaults(workspace):
    root, _ = workspace
    with _client(_config(root), root) as client:
        payload = client.get("/api/v1/admin/settings").json()
    assert payload["market"]["instruments"] == ["BTC-USDT-SWAP"]
    assert payload["market"]["bars"] == ["1m", "1H"]
    assert payload["data"]["interval_seconds"] == 3
    values = {item["value"] for item in payload["limits"]["bars"]}
    assert {"1m", "5m", "1H", "4H", "1D", "1Y"} <= values
    assert payload["write_enabled"] is False
    assert "override_file" not in payload
    assert "runtime_overrides" not in payload
    assert "root" not in payload["data"]


def test_write_is_disabled_without_a_token(workspace):
    root, _ = workspace
    with _client(_config(root), root) as client:
        response = client.put("/api/v1/admin/settings", json={"market": {"bars": ["1m"]}})
    assert response.status_code == 503
    assert "admin_token" not in response.json()["detail"]


def test_token_is_required_and_checked(workspace):
    root, _ = workspace
    with _client(_config(root, admin_token="s3cret"), root) as client:
        assert client.put("/api/v1/admin/settings", json={"market": {"bars": ["1m"]}}).status_code == 401
        assert client.put("/api/v1/admin/settings", headers={"Authorization": "Bearer wrong"},
                          json={"market": {"bars": ["1m"]}}).status_code == 403
        assert client.get("/api/v1/admin/settings").json()["write_enabled"] is True


def test_save_persists_hot_applies_and_validates(workspace):
    root, override = workspace
    with _client(_config(root, admin_token="s3cret"), root) as client:
        headers = {"Authorization": "Bearer s3cret"}
        response = client.put("/api/v1/admin/settings", headers=headers, json={
            "market": {"instruments": ["btc-usdt-swap", "eth-usdt-swap"],
                       "bars": ["1m", "5m", "1H"], "candle_limit": 250,
                       }, 
            "data": {"interval_seconds": 6},
            "trade": {"side": "sell", "size": "2.5", "taker_fee_rate": 0.001},
            "strategy": {"version": "trend_rider", "account_equity": 5000,
                         "risk_per_trade": 0.01},
        })
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["applied"]["instruments"] == ["BTC-USDT-SWAP", "ETH-USDT-SWAP"]
        assert body["applied"]["bars"] == ["1m", "5m", "1H"]
        assert body["applied"]["interval_seconds"] == 6
        assert body["market"]["candle_limit"] == 250
        assert body["trade"]["side"] == "sell"
        assert body["trade"]["size"] == "2.5"
        assert body["strategy"]["version"] == "trend_rider"
        assert body["strategy"]["account_equity_configured"] is True
        assert "account_equity" not in body["strategy"]
        assert body["applied"]["generation"] >= 2
        # Persisted for the next start.
        stored = read_runtime_overrides(override)
        assert stored["market"]["bars"] == ["1m", "5m", "1H"]
        assert stored["trade"]["side"] == "sell"
        assert stored["strategy"]["risk_per_trade"] == 0.01
        # Invalid requests are rejected and leave the file untouched.
        bad = client.put("/api/v1/admin/settings", headers=headers,
                         json={"market": {"bars": ["9m"]}})
        assert bad.status_code == 422
        # FastAPI returns structured validation errors; the rejected value is
        # inside the detail list rather than a single string.
        assert "9m" in json.dumps(bad.json()["detail"])
        assert client.put("/api/v1/admin/settings", headers=headers,
                          json={"data": {"interval_seconds": 0}}).status_code == 422
        assert client.put("/api/v1/admin/settings", headers=headers,
                          json={"market": {"instruments": [f"A{i}" for i in range(61)]}}).status_code == 422
        assert client.put("/api/v1/admin/settings", headers=headers,
                          json={"market": {"instruments": ["../../etc/passwd"]}}).status_code == 422
        assert client.put("/api/v1/admin/settings", headers=headers,
                          json={"trade": {"size": "1; DROP TABLE"}}).status_code == 422
        assert client.put("/api/v1/admin/settings", headers=headers,
                          json={"logs": {"level": "DEBUG"}}).status_code == 422
        assert read_runtime_overrides(override)["market"]["bars"] == ["1m", "5m", "1H"]


def test_empty_selection_falls_back_to_defaults(workspace):
    root, _ = workspace
    config = _config(root)
    market = MarketService(config)
    collector = CollectorManager(config, enabled=False)
    service = SettingsService(config, collector=collector, market=market)
    result = service.update({"market": {"instruments": [], "bars": []}, "data": {}}, config)
    assert result["market"]["instruments"] == ["BTC-USDT-SWAP"]
    assert result["market"]["bars"] == ["1m", "1H"]


def test_safe_settings_view_and_extended_runtime_overrides(workspace):
    root, override = workspace
    config = AppConfig.from_mapping({
        "okx": {"api_key": "api-marker", "secret_key": "secret-marker", "passphrase": "pass-marker"},
        "market": {"instruments": ["BTC-USDT-SWAP"], "bars": ["1m"]},
        "data": {"root": str(root / "private-data")},
        "logs": {"root": str(root / "private-logs")},
        "server": {"admin_token": "write-marker"},
        "strategy": {"account_equity": 123456},
    }, source_path=root / "private-config.toml")
    market = MarketService(config)
    collector = CollectorManager(config, enabled=False)
    service = SettingsService(config, collector=collector, market=market)

    public = service.public()
    SettingsResponse.model_validate(public)
    ConfigResponse.model_validate(configuration(config))
    encoded = json.dumps(public)
    for private_value in ("api-marker", "secret-marker", "pass-marker", "write-marker",
                          "private-data", "private-logs", "private-config.toml", "123456"):
        assert private_value not in encoded
    assert public["strategy"]["account_equity_configured"] is True

    request = SettingsUpdate.model_validate({
        "market": {"instruments": ["BTC-USDT-SWAP", "RIVER-USDT-SWAP"], "bars": ["1m", "5m"],
                   "candle_limit": 250},
        "data": {"interval_seconds": 1},
        "trade": {"side": "sell", "size": "2.5"},
        "strategy": {"version": "trend_rider", "risk_per_trade": 0.01},
    })
    result = service.update(request.model_dump(exclude_unset=True), config)
    assert result["market"]["instruments"][-1] == "RIVER-USDT-SWAP"
    assert result["data"]["interval_seconds"] == 1
    assert result["trade"]["size"] == "2.5"
    assert result["strategy"]["version"] == "trend_rider"
    assert "override_file" not in result
    stored = read_runtime_overrides(override)
    assert stored["market"]["candle_limit"] == 250
    assert stored["trade"]["side"] == "sell"
    assert stored["strategy"]["risk_per_trade"] == 0.01


def test_instrument_crud_is_saved_and_hot_applied(workspace):
    root, override = workspace
    config = _config(root)
    service = SettingsService(
        config,
        collector=CollectorManager(config, enabled=False),
        market=MarketService(config),
        path=override,
    )

    created = service.update({
        "market": {"instruments": ["BTC-USDT-SWAP", "RIVER-USDT-SWAP"]},
    }, service.config)
    assert created["market"]["instruments"] == ["BTC-USDT-SWAP", "RIVER-USDT-SWAP"]
    assert created["collector"]["instruments_list"] == ["BTC-USDT-SWAP", "RIVER-USDT-SWAP"]

    updated = service.update({
        "market": {
            "instruments": ["BTC-USDT-SWAP", "ETH-USDT-SWAP"],
        },
    }, service.config)
    assert updated["market"]["instruments"] == ["BTC-USDT-SWAP", "ETH-USDT-SWAP"]

    deleted = service.update({
        "market": {"instruments": ["ETH-USDT-SWAP"]},
    }, service.config)
    assert deleted["market"]["instruments"] == ["ETH-USDT-SWAP"]
    assert deleted["collector"]["instruments_list"] == ["ETH-USDT-SWAP"]
    assert read_runtime_overrides(override)["market"]["instruments"] == ["ETH-USDT-SWAP"]


def test_instrument_reorder_is_saved_and_drives_display_order(workspace):
    root, override = workspace
    config = _config(root)
    market = MarketService(config)
    service = SettingsService(
        config,
        collector=CollectorManager(config, enabled=False),
        market=market,
        path=override,
    )

    created = service.update({
        "market": {"instruments": ["BTC-USDT-SWAP", "ETH-USDT-SWAP"]},
    }, service.config)
    assert created["market"]["instruments"] == ["BTC-USDT-SWAP", "ETH-USDT-SWAP"]

    reordered = service.update({
        "market": {"instruments": ["ETH-USDT-SWAP", "BTC-USDT-SWAP"]},
    }, service.config)
    assert reordered["market"]["instruments"] == ["ETH-USDT-SWAP", "BTC-USDT-SWAP"]
    assert reordered["collector"]["instruments_list"] == ["ETH-USDT-SWAP", "BTC-USDT-SWAP"]
    assert read_runtime_overrides(override)["market"]["instruments"] == [
        "ETH-USDT-SWAP", "BTC-USDT-SWAP",
    ]
    # The overview is what the dashboard renders, so it must follow the saved order.
    assert [row["inst_id"] for row in market.overview()["instruments"]] == [
        "ETH-USDT-SWAP", "BTC-USDT-SWAP",
    ]


@pytest.mark.parametrize("payload", [
    {"market": {"instruments": ["../../etc/passwd"]}},
    {"market": {"bars": ["1m\\n[server]\\nadmin_token=bad"]}},
    {"trade": {"size": "1; DROP TABLE"}},
    {"trade": {"size": "0"}},
    {"logs": {"level": "DEBUG"}},
])
def test_settings_schema_rejects_injection_and_non_editable_fields(payload):
    with pytest.raises(ValueError):
        SettingsUpdate.model_validate(payload)


def test_saved_overrides_are_loaded_on_restart(workspace):
    root, override = workspace
    with _client(_config(root, admin_token="s3cret"), root) as client:
        client.put("/api/v1/admin/settings", headers={"Authorization": "Bearer s3cret"},
                   json={"market": {"bars": ["1m", "4H"]}, "data": {"interval_seconds": 9},
                         "strategy": {"version": "trend_rider"}})
    reloaded = AppConfig.from_file(None)
    assert reloaded.market.bars == ("1m", "4H")
    assert reloaded.data.interval_seconds == 9
    assert reloaded.strategy.version == "trend_rider"


def test_unknown_section_is_rejected(workspace):
    root, _ = workspace
    config = _config(root)
    service = SettingsService(config, collector=CollectorManager(config, enabled=False),
                              market=MarketService(config))
    with pytest.raises(SettingsError):
        service.update({"market": {"bars": ["9m"]}}, config)
    assert json.dumps(read_runtime_overrides(Path(root / "runtime.toml"))) in {"{}"}
