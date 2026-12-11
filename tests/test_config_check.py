"""TOML is the only configuration source.

These tests guard the invariant that motivated the refactor: one file
(config/config.toml) configures everything, the check CLI reads that same file,
and docker compose interpolates nothing.
"""

from __future__ import annotations

from pathlib import Path

from trade.infrastructure.config import AppConfig
from trade.interfaces.cli.check import effective_config_path, verify


def _raw(**overrides):
    base = {
        "okx": {"api_key": "k", "secret_key": "s", "passphrase": "p", "proxy": ""},
        "server": {"admin_token": "trade-admin-2026"},
    }
    for section, values in overrides.items():
        base.setdefault(section, {}).update(values)
    return base


def test_verify_reports_missing_secrets_and_token():
    problems = verify({"okx": {}, "server": {}}, check_proxy=False)
    text = "\n".join(problems)
    assert "okx.api_key" in text
    assert "admin_token" in text


def test_verify_accepts_complete_config_without_probing():
    assert verify(_raw(), check_proxy=False) == []


def test_verify_flags_a_short_admin_token():
    problems = verify(_raw(server={"admin_token": "short"}), check_proxy=False)
    assert "太短" in "\n".join(problems)


def test_config_path_resolution(monkeypatch):
    monkeypatch.delenv("TRADE_CONFIG", raising=False)
    assert effective_config_path() == Path("config/config.toml")
    assert effective_config_path("/etc/trade.toml") == Path("/etc/trade.toml")
    monkeypatch.setenv("TRADE_CONFIG", "/tmp/custom.toml")
    assert effective_config_path() == Path("/tmp/custom.toml")


def test_example_config_parses_and_has_no_docker_section():
    example = Path("config/config.example.toml")
    if not example.exists():
        return
    config = AppConfig.from_file(example, with_overrides=False)
    assert config.server.admin_token == ""
    # The example must not ship a hard-coded proxy.
    assert config.okx.proxy == ""
    assert not hasattr(config, "docker")


def test_compose_declares_no_variables():
    """No ${VAR} interpolation and no env_file: compose only says how to run."""
    compose = Path("compose.yaml").read_text(encoding="utf-8")
    body = "\n".join(line for line in compose.splitlines() if not line.lstrip().startswith("#"))
    assert "${" not in body
    assert "env_file" not in body
    assert "network_mode: host" in body


def test_repository_has_no_env_file():
    assert not Path(".env").exists()
