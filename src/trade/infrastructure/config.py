"""Typed application configuration.

The TOML file is the single source of truth: no code path reads per-field
environment variables, so what the file says is what runs. Secrets are never
required for public market data; authenticated account endpoints validate
credentials at call time.

Resolution order for the configuration file:

1. an explicit path (CLI --config or TRADE_CONFIG);
2. config/config.toml;
3. config.toml;
4. built-in defaults (public endpoints only).
"""

from __future__ import annotations

import json
import logging
import math
import os
import tempfile
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger("trade.config")


class ConfigError(ValueError):
    """Raised when configuration values are missing or invalid."""


SUPPORTED_STRATEGIES = ("v3", "trend_rider", "v2", "legacy", "reversal")
DEFAULT_CONFIG_PATHS = (Path("config/config.toml"), Path("config.toml"))
RUNTIME_OVERRIDE_KEYS = {
    "market": {"instruments", "bars", "candle_limit"},
    "data": {"interval_seconds"},
    "trade": {
        "td_mode", "side", "ord_type", "size", "cost", "price", "leverage",
        "trigger_price", "stop_loss_price", "take_profit_price", "taker_fee_rate",
        "slippage_rate", "reduce_only", "pos_side",
    },
    "strategy": {"version", "account_equity", "contract_value", "lot_size", "risk_per_trade"},
}


def _or_default(value: Any, default: Any) -> Any:
    """The TOML value when the key is present, otherwise the dataclass default."""
    return default if value is None else value


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _as_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, ""):
        return default
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"expected a number, got {value!r}") from exc


def _string_tuple(value: Any, *, uppercase: bool = False) -> tuple[str, ...]:
    if value in (None, ""):
        return ()
    if isinstance(value, str):
        items = (item.strip() for item in value.split(","))
    else:
        items = (str(item).strip() for item in value)
    values = [item for item in items if item]
    if uppercase:
        values = [item.upper() for item in values]
    return tuple(dict.fromkeys(values))


def _optional_string(value: Any) -> str | None:
    return str(value) if value not in (None, "") else None


def runtime_override_path(data_root: Path | str | None = None) -> Path:
    """Location of admin-page overrides.

    Lives in the writable data directory because config/ is commonly mounted
    read-only in containers. ``set_runtime_override_path`` redirects it for
    tests; nothing is read from the environment.
    """
    if _RUNTIME_OVERRIDE_PATH is not None:
        return _RUNTIME_OVERRIDE_PATH
    root = Path(data_root) if data_root is not None else Path("data")
    return root / "runtime.toml"


def set_runtime_override_path(path: str | Path | None) -> None:
    """Point overrides at another file (tests); ``None`` restores the default."""
    global _RUNTIME_OVERRIDE_PATH
    _RUNTIME_OVERRIDE_PATH = Path(path) if path is not None else None


_RUNTIME_OVERRIDE_PATH: Path | None = None


def resolve_overrides(config: AppConfig, overrides: Mapping[str, Mapping[str, Any]]) -> AppConfig:
    """Apply runtime overrides on top of a validated configuration.

    Overrides are values an operator changed from the admin page. They are
    merged per section and re-validated by constructing a new AppConfig, so an
    invalid combination is rejected before it can reach running services.
    """
    raw: dict[str, Any] = {}
    for section in ("okx", "market", "trade", "data", "logs", "server", "strategy"):
        current = getattr(config, section)
        raw[section] = {name: getattr(current, name) for name in current.__dataclass_fields__}
    raw["market"]["instruments"] = list(config.market.instruments)
    raw["market"]["bars"] = list(config.market.bars)
    raw["server"]["cors_origins"] = list(config.server.cors_origins)
    raw["data"]["root"] = str(config.data.root)
    raw["logs"]["root"] = str(config.logs.root)
    if config.server.static_dir is not None:
        raw["server"]["static_dir"] = str(config.server.static_dir)
    if config.strategy.validation_report is not None:
        raw["strategy"]["validation_report"] = str(config.strategy.validation_report)

    for section, values in overrides.items():
        if section not in RUNTIME_OVERRIDE_KEYS:
            raise ConfigError(f"unknown runtime setting {section!r}")
        unknown = set(values) - RUNTIME_OVERRIDE_KEYS[section]
        if unknown:
            raise ConfigError(f"unsupported runtime setting in {section!r}")
        raw[section].update(values)

    return AppConfig.from_mapping(raw, source_path=config.source_path)


def read_runtime_overrides(path: Path | None = None) -> dict[str, Any]:
    path = Path(path) if path else runtime_override_path()
    """Per-section runtime overrides written by the admin page (may be absent)."""
    if not path.exists():
        return {}
    try:
        with path.open("rb") as handle:
            data = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.warning("runtime overrides unreadable (%s): %s", path, exc)
        return {}
    result: dict[str, Any] = {}
    for section, values in data.items():
        allowed = RUNTIME_OVERRIDE_KEYS.get(section)
        if allowed and isinstance(values, dict):
            result[section] = {
                key: (list(value) if isinstance(value, tuple) else value)
                for key, value in values.items() if key in allowed
            }
    return result


def _merge_raw(raw: Mapping[str, Any], overrides: Mapping[str, Any]) -> dict[str, Any]:
    """Overlay section dictionaries from runtime overrides onto raw TOML."""
    merged = {section: dict(values) if isinstance(values, dict) else values
              for section, values in raw.items()}
    for section, values in overrides.items():
        if isinstance(values, dict):
            merged.setdefault(section, {})
            merged[section].update(values)
    return merged


def merge_overrides(*sources: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Later sources win per key; sections are merged shallowly."""
    merged: dict[str, dict[str, Any]] = {}
    for source in sources:
        for section, values in source.items():
            merged.setdefault(section, {}).update(dict(values))
    return merged


def dump_toml(values: Mapping[str, Mapping[str, Any]]) -> str:
    """Render a small, deterministic TOML file for runtime overrides."""

    def render(value: Any) -> str:  # noqa: PLR0911 - one return per TOML type
        if value is None:
            return '""'
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, (int, float)):
            return repr(value)
        if isinstance(value, Path):
            return json.dumps(str(value), ensure_ascii=False)
        if isinstance(value, (list, tuple)):
            return "[" + ", ".join(render(item) for item in value) + "]"
        return json.dumps(str(value), ensure_ascii=False)

    lines = ["# Runtime overrides written by the admin page.",
             "# Regenerated atomically on every save; edit config/config.toml for defaults.", ""]
    for section in RUNTIME_OVERRIDE_KEYS:
        entries = values.get(section) or {}
        unknown = set(entries) - RUNTIME_OVERRIDE_KEYS[section]
        if unknown:
            raise ConfigError(f"unsupported runtime setting in {section!r}")
        lines.append(f"[{section}]")
        for key, value in entries.items():
            lines.append(f"{key} = {render(value)}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def write_runtime_overrides(values: Mapping[str, Mapping[str, Any]],
                             path: Path | None = None) -> Path:
    """Atomically replace the runtime override file."""
    path = Path(path) if path else runtime_override_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    unknown = set(values) - RUNTIME_OVERRIDE_KEYS.keys()
    if unknown:
        raise ConfigError("unsupported runtime settings")
    payload = dump_toml(values)
    handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=".runtime-", suffix=".toml", delete=False)
    try:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    finally:
        handle.close()
    os.replace(handle.name, path)
    return path


@dataclass(slots=True, frozen=True)
class OkxConfig:
    api_key: str = ""
    secret_key: str = ""
    passphrase: str = ""
    base_url: str = "https://www.okx.com"
    # Empty keeps urllib's environment proxy discovery. "none" forces a direct
    # connection; a URL pins both HTTP and HTTPS to that proxy.
    proxy: str = ""
    timeout_seconds: float = 15.0

    def __post_init__(self) -> None:
        parsed = urlparse(self.base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ConfigError(f"okx.base_url must be an http(s) URL, got {self.base_url!r}")
        if self.timeout_seconds <= 0:
            raise ConfigError("okx.timeout_seconds must be positive")

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.secret_key and self.passphrase)


@dataclass(slots=True, frozen=True)
class MarketConfig:
    # The configured basket is the only source of instruments; the first entry
    # doubles as the single-instrument target for CLI commands.
    instruments: tuple[str, ...] = ("BTC-USDT-SWAP",)
    bars: tuple[str, ...] = ("1m", "5m", "15m", "1H", "4H")
    candle_limit: int = 200

    def __post_init__(self) -> None:
        if not self.instruments:
            raise ConfigError("market.instruments must contain at least one instrument")
        if not self.bars:
            raise ConfigError("market.bars must contain at least one timeframe")
        if not 1 <= self.candle_limit <= 300:
            raise ConfigError("market.candle_limit must be between 1 and 300")


@dataclass(slots=True, frozen=True)
class TradeConfig:
    td_mode: str = "cross"
    side: str = "buy"
    ord_type: str = "market"
    size: str = "1"
    cost: float | None = None
    price: float | None = None
    leverage: str | None = None
    trigger_price: float | None = None
    stop_loss_price: float | None = None
    take_profit_price: float | None = None
    taker_fee_rate: float = 0.0005
    slippage_rate: float = 0.0002
    reduce_only: bool = False
    pos_side: str | None = None

    def __post_init__(self) -> None:
        if self.td_mode not in {"cross", "isolated", "cash"}:
            raise ConfigError("trade.td_mode must be cross, isolated or cash")
        if self.side not in {"buy", "sell"}:
            raise ConfigError("trade.side must be buy or sell")
        if self.ord_type not in {"market", "limit", "trigger", "conditional", "oco", "move_order_stop"}:
            raise ConfigError("trade.ord_type is unsupported")
        try:
            size = float(self.size)
        except (TypeError, ValueError) as exc:
            raise ConfigError("trade.size must be a positive number") from exc
        if not math.isfinite(size) or size <= 0:
            raise ConfigError("trade.size must be a positive number")
        for name in ("cost", "price", "trigger_price", "stop_loss_price", "take_profit_price"):
            value = getattr(self, name)
            if value is not None and (not math.isfinite(value) or value <= 0):
                raise ConfigError(f"trade.{name} must be positive when set")
        if self.leverage is not None:
            try:
                leverage = int(self.leverage)
            except (TypeError, ValueError) as exc:
                raise ConfigError("trade.leverage must be an integer from 1 to 125") from exc
            if not 1 <= leverage <= 125:
                raise ConfigError("trade.leverage must be an integer from 1 to 125")
        if self.pos_side not in {None, "long", "short"}:
            raise ConfigError("trade.pos_side must be long or short")
        if not 0 <= self.taker_fee_rate < 1:
            raise ConfigError("trade.taker_fee_rate must be in [0, 1)")
        if not 0 <= self.slippage_rate < 1:
            raise ConfigError("trade.slippage_rate must be in [0, 1)")
        if self.taker_fee_rate + self.slippage_rate >= 1:
            raise ConfigError("fees plus slippage must be below 100%")


@dataclass(slots=True, frozen=True)
class DataConfig:
    root: Path = Path("data")
    interval_seconds: float = 3.0

    def __post_init__(self) -> None:
        if not math.isfinite(self.interval_seconds) or self.interval_seconds <= 0:
            raise ConfigError("data.interval_seconds must be positive")


@dataclass(slots=True, frozen=True)
class LogConfig:
    root: Path = Path("logs")
    level: str = "INFO"
    json: bool = False

    def __post_init__(self) -> None:
        if self.level.upper() not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ConfigError(f"logs.level is invalid: {self.level!r}")


@dataclass(slots=True, frozen=True)
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: tuple[str, ...] = ()
    static_dir: Path | None = None
    access_log: bool = True
    # Bearer token required by write endpoints (the admin page save action).
    # Empty means writes are disabled; set server.admin_token in config.toml.
    admin_token: str = ""
    admin_write: bool = True

    def __post_init__(self) -> None:
        if not 1 <= self.port <= 65535:
            raise ConfigError("server.port must be between 1 and 65535")


@dataclass(slots=True, frozen=True)
class StrategyConfig:
    version: str = "v3"
    validation_report: Path | None = None
    account_equity: float | None = None
    contract_value: float | None = None
    lot_size: float = 1.0
    risk_per_trade: float = 0.0025

    def __post_init__(self) -> None:
        if self.version not in SUPPORTED_STRATEGIES:
            raise ConfigError(f"strategy.version must be one of {SUPPORTED_STRATEGIES}")
        if not math.isfinite(self.risk_per_trade) or not 0 < self.risk_per_trade <= 1:
            raise ConfigError("strategy.risk_per_trade must be in (0, 1]")
        if not math.isfinite(self.lot_size) or self.lot_size <= 0:
            raise ConfigError("strategy.lot_size must be positive")
        for name in ("account_equity", "contract_value"):
            value = getattr(self, name)
            if value is not None and (not math.isfinite(value) or value <= 0):
                raise ConfigError(f"strategy.{name} must be positive when set")


@dataclass(slots=True, frozen=True)
class AppConfig:
    okx: OkxConfig = field(default_factory=OkxConfig)
    market: MarketConfig = field(default_factory=MarketConfig)
    trade: TradeConfig = field(default_factory=TradeConfig)
    data: DataConfig = field(default_factory=DataConfig)
    logs: LogConfig = field(default_factory=LogConfig)
    server: ServerConfig = field(default_factory=ServerConfig)
    strategy: StrategyConfig = field(default_factory=StrategyConfig)
    source_path: Path | None = None

    @classmethod
    def load(cls, path: str | Path | None = None) -> AppConfig:
        """Load the first existing config path, falling back to defaults."""
        candidate = path or os.getenv("TRADE_CONFIG")
        if candidate:
            return cls.from_file(candidate)
        for default in DEFAULT_CONFIG_PATHS:
            if default.exists():
                return cls.from_file(default)
        return cls()

    @classmethod
    def from_file(cls, path: str | Path | None = None, *, with_overrides: bool = True) -> AppConfig:
        """Load TOML plus the admin page's runtime overrides.

        A missing file is valid, so public endpoints work with defaults.
        Pass with_overrides=False to inspect the file exactly as written.
        """
        raw: dict[str, Any] = {}
        source: Path | None = None
        if path is not None:
            file_path = Path(path)
            if not file_path.exists():
                raise FileNotFoundError(file_path)
            with file_path.open("rb") as handle:
                raw = tomllib.load(handle)
            source = file_path
        # Admin-page overrides belong to the resolved configuration so the CLI,
        # the API and the collector share one collection plan.
        if with_overrides:
            data_root = raw.get("data", {}).get("root") or "data"
            stored = read_runtime_overrides(runtime_override_path(data_root))
            if stored:
                raw = _merge_raw(raw, stored)
        return cls.from_mapping(raw, source_path=source)

    @classmethod
    def from_mapping(cls, raw: dict[str, Any], *, source_path: Path | None = None) -> AppConfig:
        okx = raw.get("okx", {}) or {}
        market = raw.get("market", {}) or {}
        trade = raw.get("trade", {}) or {}
        data = raw.get("data", {}) or {}
        logs = raw.get("logs", {}) or {}
        server = raw.get("server", {}) or {}
        strategy = raw.get("strategy", {}) or {}
        defaults_okx = OkxConfig()
        defaults_market = MarketConfig()
        defaults_strategy = StrategyConfig()

        instruments = _string_tuple(market.get("instruments"), uppercase=True) \
            or defaults_market.instruments
        bars = _string_tuple(market.get("bars")) or defaults_market.bars

        try:
            return cls(
                okx=OkxConfig(
                    api_key=str(_or_default(okx.get("api_key"), "")),
                    secret_key=str(_or_default(okx.get("secret_key"), "")),
                    passphrase=str(_or_default(okx.get("passphrase"), "")),
                    base_url=str(_or_default(okx.get("base_url"), defaults_okx.base_url)),
                    proxy=str(_or_default(okx.get("proxy"), defaults_okx.proxy) or ""),
                    timeout_seconds=float(_or_default(
                        okx.get("timeout_seconds"), defaults_okx.timeout_seconds
                    )),
                ),
                market=MarketConfig(
                    instruments=instruments,
                    bars=bars,
                    candle_limit=int(_or_default(market.get("candle_limit"), defaults_market.candle_limit)),
                ),
                trade=TradeConfig(
                    td_mode=str(_or_default(trade.get("td_mode"), "cross")),
                    side=str(_or_default(trade.get("side"), "buy")),
                    ord_type=str(_or_default(trade.get("ord_type"), "market")),
                    size=str(_or_default(trade.get("size"), "1")),
                    cost=_as_float(trade.get("cost")),
                    price=_as_float(trade.get("price")),
                    leverage=_optional_string(trade.get("leverage")),
                    trigger_price=_as_float(trade.get("trigger_price")),
                    stop_loss_price=_as_float(trade.get("stop_loss_price")),
                    take_profit_price=_as_float(trade.get("take_profit_price")),
                    taker_fee_rate=float(_or_default(trade.get("taker_fee_rate"), 0.0005)),
                    slippage_rate=float(_or_default(trade.get("slippage_rate"), 0.0002)),
                    reduce_only=_as_bool(trade.get("reduce_only"), False),
                    pos_side=_optional_string(trade.get("pos_side")),
                ),
                data=DataConfig(
                    root=Path(str(_or_default(data.get("root"), "data"))),
                    interval_seconds=float(_or_default(data.get("interval_seconds"), 3.0)),
                ),
                logs=LogConfig(
                    root=Path(str(_or_default(logs.get("root"), "logs"))),
                    level=str(_or_default(logs.get("level"), "INFO")),
                    json=_as_bool(logs.get("json"), False),
                ),
                server=ServerConfig(
                    host=str(_or_default(server.get("host"), "127.0.0.1")),
                    port=int(_or_default(server.get("port"), 8000)),
                    cors_origins=_string_tuple(server.get("cors_origins")),
                    static_dir=(Path(str(server["static_dir"]))
                                if server.get("static_dir") else None),
                    access_log=_as_bool(server.get("access_log"), True),
                    admin_token=str(_or_default(server.get("admin_token"), "") or ""),
                    admin_write=_as_bool(server.get("admin_write"), True),
                ),
                strategy=StrategyConfig(
                    version=str(_or_default(strategy.get("version"), defaults_strategy.version)),
                    validation_report=(Path(str(strategy["validation_report"]))
                                       if strategy.get("validation_report") else None),
                    account_equity=_as_float(strategy.get("account_equity")),
                    contract_value=_as_float(strategy.get("contract_value")),
                    lot_size=float(strategy.get("lot_size", 1.0)),
                    risk_per_trade=float(strategy.get("risk_per_trade", 0.0025)),
                ),
                source_path=source_path,
            )
        except ConfigError:
            raise
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"invalid configuration: {exc}") from exc

    def instrument_universe(self) -> tuple[str, ...]:
        """Configured instrument basket (always non-empty)."""
        return self.market.instruments

    def require_credentials(self) -> None:
        missing = [
            name for name, value in (
                ("api_key", self.okx.api_key),
                ("secret_key", self.okx.secret_key),
                ("passphrase", self.okx.passphrase),
            ) if not value
        ]
        if missing:
            raise ConfigError("authenticated OKX operations require: " + ", ".join(missing))

    def as_dict(self, *, redact: bool = True) -> dict[str, Any]:
        """Serialisable, secret-free view used by the API and diagnostics."""

        def convert(value: Any) -> Any:
            if isinstance(value, Path):
                return str(value)
            if isinstance(value, tuple):
                return list(value)
            if is_dataclass(value):
                return {f.name: convert(getattr(value, f.name)) for f in fields(value)}
            return value

        payload = {f.name: convert(getattr(self, f.name)) for f in fields(self)}
        payload.pop("source_path", None)
        payload["source_path"] = str(self.source_path) if self.source_path else None
        if redact:
            payload["okx"].update(
                api_key="***" if self.okx.api_key else "",
                secret_key="***" if self.okx.secret_key else "",
                passphrase="***" if self.okx.passphrase else "",
                configured=self.okx.configured,
            )
        return payload
