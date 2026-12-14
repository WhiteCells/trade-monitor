"""Typed API contracts shared by the OpenAPI document and the React client."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StringConstraints, field_validator


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str
    uptime_seconds: float
    time: str


class CollectorStatus(BaseModel):
    enabled: bool = False
    running: bool = False
    bar: str | None = None
    instruments: int = 0
    last_run_at: str | None = None
    last_written: int = 0
    last_error: str | None = None
    consecutive_failures: int = 0
    # Effective runtime state, so a saved setting can be verified from the API.
    generation: int = 1
    interval_seconds: float | None = None
    last_reload_at: str | None = None
    last_run_seconds: float | None = None
    instruments_list: list[str] = Field(default_factory=list)
    bars_list: list[str] = Field(default_factory=list)
    schedule: dict[str, float | None] | None = None


class SystemStatus(BaseModel):
    version: str
    server_time: str
    collector: CollectorStatus


class InstrumentSummary(BaseModel):
    inst_id: str
    price: float | None = None
    change_24h_pct: float | None = None
    # Latest daily candle versus the previous daily close.
    change_1d_pct: float | None = None
    high_24h: float | None = None
    low_24h: float | None = None
    volume_24h: float | None = None
    rsi: float | None = None
    atr_pct: float | None = None
    funding_rate: float | None = None
    updated_at: str | None = None
    freshness_seconds: float | None = None
    stale: bool = False


class OverviewSummary(BaseModel):
    total: int = 0
    stale: int = 0


class OverviewResponse(BaseModel):
    generated_at: str
    instruments: list[InstrumentSummary]
    summary: OverviewSummary
    collector: CollectorStatus


class Candle(BaseModel):
    ts: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    confirm: bool = True


class CandlesResponse(BaseModel):
    inst_id: str
    bar: str
    candles: list[Candle]


class MacdRow(BaseModel):
    macd: float | None = None
    signal: float | None = None
    histogram: float | None = None


class VolumeRow(BaseModel):
    value: float | None = None
    sma: float | None = None
    ratio: float | None = None


class FeatureRow(BaseModel):
    bar: str
    price: float | None = None
    rsi: float | None = None
    macd: MacdRow | None = None
    volume: VolumeRow | None = None
    levels: dict[str, Any] | None = None
    atr: float | None = None
    period_high: float | None = None
    period_low: float | None = None
    funding_rate: float | None = None
    long_short_ratio: float | None = None


class FeaturesResponse(BaseModel):
    inst_id: str
    updated_at: str | None = None
    bars: list[FeatureRow]


class FeatureSnapshot(BaseModel):
    inst_id: str
    bar: str
    price: float | None = None
    rsi: float | None = None
    macd_histogram: float | None = None
    volume_ratio: float | None = None
    nearest_support: float | None = None
    distance_to_support_pct: float | None = None
    nearest_resistance: float | None = None
    period_high: float | None = None
    period_low: float | None = None
    funding_rate: float | None = None
    long_short_ratio: float | None = None


class LatestFeaturesResponse(BaseModel):
    bar: str
    generated_at: str
    rows: list[FeatureSnapshot]


class DataHealthItem(BaseModel):
    inst_id: str
    bar: str
    rows: int
    last_ts: str | None = None
    lag_seconds: float | None = None
    gaps: int = 0
    ok: bool = False
    issues: list[str] = Field(default_factory=list)


class DataHealthResponse(BaseModel):
    generated_at: str
    ok: bool
    instruments: list[DataHealthItem]
    errors: list[str]


class ConfigResponse(BaseModel):
    market: dict[str, Any]
    trade: dict[str, Any]
    data: dict[str, Any]
    strategy: dict[str, Any]


class BalanceRow(BaseModel):
    currency: str | None = None
    equity: float | None = None
    available: float | None = None


class PositionRow(BaseModel):
    inst_id: str | None = None
    side: str | None = None
    contracts: float | None = None
    average_price: float | None = None
    mark_price: float | None = None
    unrealised_pnl: float | None = None
    leverage: str | None = None


class AccountSummary(BaseModel):
    configured: bool
    total_equity: float | None = None
    usdt_equity: float | None = None
    adjusted_equity: float | None = None
    updated_at: str | None = None
    balances: list[BalanceRow] = Field(default_factory=list)
    positions: list[PositionRow] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    detail: str
    request_id: str | None = None

InstrumentId = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=45,
        # 服务层会把合约 ID 统一转成大写，这里接受小写输入（含 -swap 后缀），
        # 免得管理员手输小写时被 422 拒掉。
        pattern=r"(?i)^[a-z0-9]{1,20}-[a-z0-9]{1,20}-swap$",
    ),
]
BarId = Literal["1m", "3m", "5m", "15m", "30m", "1H", "2H", "4H", "6H", "12H",
                "1D", "2D", "3D", "1W", "1M", "3M", "1Y"]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class MarketSettings(RequestModel):
    instruments: list[InstrumentId] | None = Field(None, max_length=60,
                                                    description="Instruments to collect")
    bars: list[BarId] | None = Field(None, max_length=17, description="Timeframes to collect")
    candle_limit: StrictInt | None = Field(None, ge=1, le=300)


class DataSettings(RequestModel):
    interval_seconds: StrictInt | None = Field(None, ge=1, le=300)


class TradeSettings(RequestModel):
    td_mode: Literal["cross", "isolated", "cash"] | None = None
    side: Literal["buy", "sell"] | None = None
    ord_type: Literal["market", "limit", "trigger", "conditional", "oco", "move_order_stop"] | None = None
    size: Annotated[str, StringConstraints(min_length=1, max_length=40,
                                           pattern=r"^\d+(?:\.\d{1,18})?$")] | None = None
    cost: float | None = Field(None, gt=0)
    price: float | None = Field(None, gt=0)
    leverage: Annotated[str, StringConstraints(pattern=r"^(?:[1-9]|[1-9]\d|1[01]\d|12[0-5])$")] | None = None
    trigger_price: float | None = Field(None, gt=0)
    stop_loss_price: float | None = Field(None, gt=0)
    take_profit_price: float | None = Field(None, gt=0)
    taker_fee_rate: float | None = Field(None, ge=0, lt=1)
    slippage_rate: float | None = Field(None, ge=0, lt=1)
    reduce_only: bool | None = None
    pos_side: Literal["long", "short"] | None = None

    @field_validator("size")
    @classmethod
    def positive_size(cls, value: str | None) -> str | None:
        if value is not None and float(value) <= 0:
            raise ValueError("size must be positive")
        return value


class StrategySettings(RequestModel):
    version: Literal["v3", "trend_rider", "v2", "legacy", "reversal"] | None = None
    account_equity: float | None = Field(None, gt=0)
    contract_value: float | None = Field(None, gt=0)
    lot_size: float | None = Field(None, gt=0)
    risk_per_trade: float | None = Field(None, gt=0, le=1)


class SettingsUpdate(RequestModel):
    market: MarketSettings | None = None
    data: DataSettings | None = None
    trade: TradeSettings | None = None
    strategy: StrategySettings | None = None


class CollectorState(BaseModel):
    enabled: bool = False
    running: bool = False
    generation: int = 1
    bar: str | None = None
    instruments: int = 0
    instruments_list: list[str] = Field(default_factory=list)
    interval_seconds: float | None = None
    last_run_at: str | None = None
    last_reload_at: str | None = None
    last_written: int = 0
    last_error: str | None = None
    consecutive_failures: int = 0


class BarOption(BaseModel):
    value: str
    derived: bool = False
    note: str | None = None


class MarketSettingsView(BaseModel):
    instruments: list[str]
    bars: list[str]
    candle_limit: int


class DataSettingsView(BaseModel):
    interval_seconds: float


class TradeSettingsView(BaseModel):
    td_mode: str
    side: str
    ord_type: str
    size: str
    cost: float | None = None
    price: float | None = None
    leverage: str | None = None
    trigger_price: float | None = None
    stop_loss_price: float | None = None
    take_profit_price: float | None = None
    taker_fee_rate: float
    slippage_rate: float
    reduce_only: bool
    pos_side: str | None = None


class StrategySettingsView(BaseModel):
    version: str
    account_equity_configured: bool
    contract_value: float | None = None
    lot_size: float
    risk_per_trade: float


class SettingsLimits(BaseModel):
    bars: list[BarOption]
    min_interval_seconds: float
    max_interval_seconds: float
    max_instruments: int
    strategies: list[str]


class AppliedSettings(BaseModel):
    generation: int
    instruments: list[str]
    bars: list[str]
    interval_seconds: float


class C2CQuote(BaseModel):
    """One C2C advertisement, priced in the quote currency."""

    ad_id: str
    side: str
    merchant_side: str
    merchant: str
    price: str
    available_amount: str
    min_amount: str
    max_amount: str
    payment_methods: list[str]
    completed_rate: float | None = None
    completed_orders: int | None = None


class C2CQuotesResponse(BaseModel):
    collected_at: str
    base_currency: str
    quote_currency: str
    amount: str | None = None
    payment_methods: list[str] = []
    matched_counts: dict[str, int] = {}
    quotes: dict[str, list[C2CQuote]] = {}


class CatalogInstrument(BaseModel):
    """One tradable contract offered by the search endpoint."""

    inst_id: str
    base_ccy: str
    quote_ccy: str


class SettingsResponse(BaseModel):
    market: MarketSettingsView
    data: DataSettingsView
    trade: TradeSettingsView
    strategy: StrategySettingsView
    collector: CollectorState
    limits: SettingsLimits
    updated_at: str | None = None
    write_enabled: bool = False
    applied: AppliedSettings | None = None


class AdminWriteStatus(BaseModel):
    write_enabled: bool
    token_required: bool

