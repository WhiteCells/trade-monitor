import { describe, expect, it } from "vitest";

import type { FeatureRow } from "../api/types";
import {
  barLabel,
  barSeconds,
  isChartBar,
  sortFeatureRows,
} from "./constants";

function feature(bar: string): FeatureRow {
  return {
    bar,
    price: 1,
    rsi: 50,
    macd: null,
    volume: null,
    levels: null,
    period_high: null,
    period_low: null,
    funding_rate: null,
    long_short_ratio: null,
  };
}

describe("constants", () => {
  it("校验 K 线周期", () => {
    expect(isChartBar("1H")).toBe(true);
    expect(isChartBar("1W")).toBe(false);
    expect(isChartBar(null)).toBe(false);
  });

  it("提供中文周期标签与秒数", () => {
    expect(barLabel("4H")).toBe("4 小时");
    expect(barLabel("unknown")).toBe("unknown");
    expect(barSeconds("1D")).toBe(86_400);
    expect(barSeconds("unknown")).toBe(60);
  });

  it("按 9 周期顺序排序，未知周期置后", () => {
    const sorted = sortFeatureRows([
      feature("1Y"),
      feature("unknown"),
      feature("1m"),
      feature("4H"),
    ]);
    expect(sorted.map((row) => row.bar)).toEqual([
      "1m",
      "4H",
      "1Y",
      "unknown",
    ]);
  });
});
