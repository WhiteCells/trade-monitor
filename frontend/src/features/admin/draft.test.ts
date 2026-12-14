import { describe, expect, it } from "vitest";

import { draftFrom, moved, sameDraft, sameOrder, sameSet, toggled } from "./draft";

const settings = {
  market: { instruments: ["BTC-USDT-SWAP"], bars: ["1m", "1H"], candle_limit: 300 },
  data: { interval_seconds: 3 },
  trade: {
    td_mode: "cross", side: "buy", ord_type: "market", size: "1", cost: null,
    price: null, leverage: null, trigger_price: null, stop_loss_price: null,
    take_profit_price: null, taker_fee_rate: 0.0005, slippage_rate: 0.0002,
    reduce_only: false, pos_side: null,
  },
  strategy: {
    version: "v3", account_equity_configured: false, contract_value: null,
    lot_size: 1, risk_per_trade: 0.0025,
  },
} as const;

describe("后台草稿", () => {
  it("从服务端设置生成草稿", () => {
    const draft = draftFrom(settings as never);
    expect(draft.instruments).toEqual(["BTC-USDT-SWAP"]);
    expect(draft.bars).toEqual(["1m", "1H"]);
    expect(draft.interval).toBe(3);
    expect(draft.accountEquity).toBe("");
  });

  it("未加载时给出占位草稿", () => {
    const draft = draftFrom(undefined);
    expect(draft.instruments).toEqual([]);
    expect(draft.bars).toEqual([]);
    expect(draft.interval).toBe(3);
  });

  it("采集列表为空时草稿保持为空", () => {
    const draft = draftFrom({
      ...settings,
      market: { ...settings.market, instruments: [] },
    } as never);
    expect(draft.instruments).toEqual([]);
  });

  it("勾选与取消勾选保持顺序", () => {
    expect(toggled(["a"], "b")).toEqual(["a", "b"]);
    expect(toggled(["a", "b"], "a")).toEqual(["b"]);
  });

  it("集合比较忽略顺序", () => {
    expect(sameSet(["1m", "5m"], ["5m", "1m"])).toBe(true);
    expect(sameSet(["1m"], ["1m", "5m"])).toBe(false);
  });

  it("合约顺序变化算改动，周期顺序不算", () => {
    const two = {
      ...settings,
      market: { ...settings.market, instruments: ["BTC-USDT-SWAP", "ETH-USDT-SWAP"] },
    };
    const draft = draftFrom(two as never);
    expect(sameDraft(draft, { ...draft, instruments: [...draft.instruments] })).toBe(true);
    expect(sameDraft(draft, {
      ...draft,
      instruments: ["ETH-USDT-SWAP", "BTC-USDT-SWAP"],
    })).toBe(false);
    expect(sameDraft(draft, {
      ...draft,
      bars: ["1H", "1m"],
    })).toBe(true);
    expect(sameOrder(["a", "b"], ["a", "b"])).toBe(true);
    expect(sameOrder(["a", "b"], ["b", "a"])).toBe(false);
  });

  it("相邻移动保持其余顺序", () => {
    expect(moved(["a", "b", "c"], 0, 1)).toEqual(["b", "a", "c"]);
    expect(moved(["a", "b", "c"], 2, 0)).toEqual(["c", "a", "b"]);
    expect(moved(["a", "b"], 0, -1)).toEqual(["a", "b"]);
    expect(moved(["a", "b"], 1, 2)).toEqual(["a", "b"]);
  });
});
