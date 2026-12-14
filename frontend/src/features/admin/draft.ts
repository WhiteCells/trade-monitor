import type { AdminSettings } from "../../api/types";

export interface Draft {
  instruments: string[];
  bars: string[];
  candleLimit: number;
  interval: number;
  tdMode: AdminSettings["trade"]["td_mode"];
  side: AdminSettings["trade"]["side"];
  orderType: string;
  size: string;
  cost: string;
  price: string;
  leverage: string;
  triggerPrice: string;
  stopLossPrice: string;
  takeProfitPrice: string;
  takerFeeRate: number;
  slippageRate: number;
  reduceOnly: boolean;
  posSide: "" | "long" | "short";
  strategyVersion: string;
  accountEquityConfigured: boolean;
  accountEquity: string;
  clearAccountEquity: boolean;
  contractValue: string;
  lotSize: number;
  riskPerTrade: number;
}

export function draftFrom(data: AdminSettings | undefined): Draft {
  if (!data) {
    return {
      instruments: [], bars: [], candleLimit: 300,
      interval: 3, tdMode: "cross", side: "buy",
      orderType: "market", size: "1", cost: "", price: "", leverage: "",
      triggerPrice: "", stopLossPrice: "", takeProfitPrice: "", takerFeeRate: 0.0005,
      slippageRate: 0.0002, reduceOnly: false, posSide: "", strategyVersion: "v3",
      accountEquityConfigured: false, accountEquity: "", clearAccountEquity: false,
      contractValue: "", lotSize: 1, riskPerTrade: 0.0025,
    };
  }
  return {
    instruments: [...data.market.instruments],
    bars: [...data.market.bars],
    candleLimit: data.market.candle_limit,
    interval: data.data.interval_seconds,
    tdMode: data.trade.td_mode,
    side: data.trade.side,
    orderType: data.trade.ord_type,
    size: data.trade.size,
    cost: data.trade.cost === null ? "" : String(data.trade.cost),
    price: data.trade.price === null ? "" : String(data.trade.price),
    leverage: data.trade.leverage ?? "",
    triggerPrice: data.trade.trigger_price === null ? "" : String(data.trade.trigger_price),
    stopLossPrice: data.trade.stop_loss_price === null ? "" : String(data.trade.stop_loss_price),
    takeProfitPrice: data.trade.take_profit_price === null ? "" : String(data.trade.take_profit_price),
    takerFeeRate: data.trade.taker_fee_rate,
    slippageRate: data.trade.slippage_rate,
    reduceOnly: data.trade.reduce_only,
    posSide: data.trade.pos_side ?? "",
    strategyVersion: data.strategy.version,
    accountEquityConfigured: data.strategy.account_equity_configured,
    accountEquity: "",
    clearAccountEquity: false,
    contractValue: data.strategy.contract_value === null ? "" : String(data.strategy.contract_value),
    lotSize: data.strategy.lot_size,
    riskPerTrade: data.strategy.risk_per_trade,
  };
}

export function sameDraft(a: Draft, b: Draft): boolean {
  const { instruments: aInstruments, bars: aBars, ...aFields } = a;
  const { instruments: bInstruments, bars: bBars, ...bFields } = b;
  return JSON.stringify(aFields) === JSON.stringify(bFields)
    // 合约顺序就是首页与行情列表的展示顺序，所以顺序变化也算改动；
    // 周期由固定选项渲染，顺序无意义，仍按集合比较。
    && sameOrder(aInstruments, bInstruments)
    && sameSet(aBars, bBars);
}

export function moved(list: string[], from: number, to: number): string[] {
  if (from === to || to < 0 || to >= list.length) return list;
  const next = [...list];
  const [item] = next.splice(from, 1);
  if (item === undefined) return list;
  next.splice(to, 0, item);
  return next;
}

export function sameOrder(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((item, index) => item === b[index]);
}

export function toggled(list: string[], value: string): string[] {
  return list.includes(value) ? list.filter((item) => item !== value) : [...list, value];
}

export function sameSet(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false;
  const set = new Set(a);
  return b.every((item) => set.has(item));
}
