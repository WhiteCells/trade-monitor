/** 与服务端 /api/v1 严格对应的类型定义。 */

export interface HealthStatus {
  status: string;
  version: string;
  uptime_seconds: number;
  time: string;
}

export interface CollectorStatus {
  enabled: boolean;
  running: boolean;
  last_run_at: string | null;
  last_error: string | null;
  consecutive_failures: number;
  instruments: number;
  last_written: number;
  bar: string | null;
}

export interface SystemStatus {
  version: string;
  server_time: string;
  collector: CollectorStatus;
}

export interface MarketConfig {
  instruments: string[];
  bars: string[];
  candle_limit: number;
}

export interface DataConfig {
  interval_seconds: number;
}

export interface TradeConfig {
  td_mode: "cross" | "isolated" | "cash";
  side: "buy" | "sell";
  ord_type: string;
  size: string;
  cost: number | null;
  price: number | null;
  leverage: string | null;
  trigger_price: number | null;
  stop_loss_price: number | null;
  take_profit_price: number | null;
  taker_fee_rate: number;
  slippage_rate: number;
  reduce_only: boolean;
  pos_side: "long" | "short" | null;
}

export interface StrategyConfig {
  version: string;
  account_equity_configured: boolean;
  contract_value: number | null;
  risk_per_trade: number;
  lot_size: number;
}

export interface AppConfig {
  market: MarketConfig;
  data: DataConfig;
  trade: Pick<TradeConfig, "td_mode" | "side" | "ord_type" | "size" | "taker_fee_rate" | "slippage_rate">;
  strategy: StrategyConfig;
}

export interface Candle {
  ts: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  confirm: boolean;
}

/** C2C（法币）报价：一条商家挂单。 */
export interface C2CQuote {
  ad_id: string;
  side: "buy" | "sell";
  merchant_side: "buy" | "sell";
  merchant: string;
  price: string;
  available_amount: string;
  min_amount: string;
  max_amount: string;
  payment_methods: string[];
  completed_rate: number | null;
  completed_orders: number | null;
}

export interface C2CQuotesResponse {
  collected_at: string;
  base_currency: string;
  quote_currency: string;
  amount: string | null;
  payment_methods: string[];
  matched_counts: Record<string, number>;
  quotes: Record<"buy" | "sell", C2CQuote[]>;
}

/** 后台新增合约时的搜索结果（OKX 可交易永续）。 */
export interface CatalogInstrument {
  inst_id: string;
  base_ccy: string;
  quote_ccy: string;
}

export interface InstrumentSummary {
  inst_id: string;
  price: number | null;
  change_24h_pct: number | null;
  /** 最新日线相对昨日收盘的涨跌幅。 */
  change_1d_pct: number | null;
  high_24h: number | null;
  low_24h: number | null;
  volume_24h: number | null;
  rsi: number | null;
  atr_pct: number | null;
  /** 合约级资金费率（小数，每 8 小时结算一次）。 */
  funding_rate: number | null;
  updated_at: string | null;
  freshness_seconds: number | null;
  stale: boolean;
}

export interface MarketSummary {
  total: number;
  stale: number;
}

export interface MarketOverview {
  generated_at: string;
  instruments: InstrumentSummary[];
  summary: MarketSummary;
  collector: CollectorStatus;
}

export interface CandlesResponse {
  inst_id: string;
  bar: string;
  candles: Candle[];
}

export interface MacdFeature {
  macd: number | null;
  signal: number | null;
  histogram: number | null;
}

export interface VolumeFeature {
  value: number | null;
  sma: number | null;
  ratio: number | null;
}

export interface LevelsFeature {
  nearest_support: number | null;
  nearest_resistance: number | null;
  distance_to_support_pct: number | null;
}

export interface FeatureRow {
  bar: string;
  price: number | null;
  rsi: number | null;
  macd: MacdFeature | null;
  volume: VolumeFeature | null;
  levels: LevelsFeature | null;
  period_high: number | null;
  period_low: number | null;
  funding_rate: number | null;
  long_short_ratio: number | null;
}

export interface InstrumentFeatures {
  inst_id: string;
  updated_at: string | null;
  bars: FeatureRow[];
}

export interface FeatureSnapshot {
  inst_id: string;
  bar: string;
  price: number | null;
  rsi: number | null;
  macd_histogram: number | null;
  volume_ratio: number | null;
  nearest_support: number | null;
  distance_to_support_pct: number | null;
  nearest_resistance: number | null;
  period_high: number | null;
  period_low: number | null;
  funding_rate: number | null;
  long_short_ratio: number | null;
}

export interface LatestFeaturesResponse {
  bar: string;
  generated_at: string;
  rows: FeatureSnapshot[];
}

export interface DataHealthItem {
  inst_id: string;
  bar: string;
  rows: number;
  last_ts: string | null;
  lag_seconds: number | null;
  gaps: number;
  ok: boolean;
  issues?: string[];
}

export interface DataHealthResponse {
  generated_at: string;
  ok: boolean;
  instruments: DataHealthItem[];
  errors: string[];
}

/* ---------- 后台设置 ---------- */
export interface BarOption {
  value: string;
  derived: boolean;
  note: string | null;
}

export interface AdminCollectorStatus {
  enabled: boolean;
  running: boolean;
  generation: number;
  bar: string | null;
  instruments: number;
  instruments_list: string[];
  interval_seconds: number | null;
  last_run_at: string | null;
  last_reload_at: string | null;
  last_written: number;
  last_error: string | null;
  consecutive_failures: number;
}

export interface AdminSettings {
  market: {
    instruments: string[];
    bars: string[];
    candle_limit: number;
  };
  data: {
    interval_seconds: number;
  };
  trade: TradeConfig;
  strategy: StrategyConfig;
  collector: AdminCollectorStatus;
  limits: {
    bars: BarOption[];
    min_interval_seconds: number;
    max_interval_seconds: number;
    max_instruments: number;
    strategies: string[];
  };
  updated_at: string | null;
  write_enabled: boolean;
  applied?: {
    generation: number;
    instruments: string[];
    bars: string[];
    interval_seconds: number;
  } | null;
}

export interface SettingsPayload {
  market?: {
    instruments?: string[];
    bars?: string[];
    candle_limit?: number;
  };
  data?: {
    interval_seconds?: number;
  };
  trade?: {
    td_mode?: TradeConfig["td_mode"];
    side?: TradeConfig["side"];
    ord_type?: string;
    size?: string;
    cost?: number | null;
    price?: number | null;
    leverage?: string | null;
    trigger_price?: number | null;
    stop_loss_price?: number | null;
    take_profit_price?: number | null;
    taker_fee_rate?: number;
    slippage_rate?: number;
    reduce_only?: boolean;
    pos_side?: TradeConfig["pos_side"];
  };
  strategy?: {
    version?: string;
    account_equity?: number | null;
    contract_value?: number | null;
    lot_size?: number;
    risk_per_trade?: number;
  };
}

