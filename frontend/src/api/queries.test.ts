import { describe, expect, it } from "vitest";

import { clampInterval } from "./queries";

const base = {
  market: { instruments: [], bars: ["1m"], candle_limit: 300 },
  data: { interval_seconds: 3 },
  collector: {} as never,
  trade: {} as never,
  strategy: {} as never,
  limits: {} as never,
  updated_at: null,
  write_enabled: false,
};

describe("前端轮询与采集间隔对齐", () => {
  it("默认回退到 1 秒，与首页节拍一致", () => {
    expect(clampInterval(undefined)).toBe(1000);
  });

  it("使用后端采集间隔", () => {
    expect(clampInterval({ ...base, data: { interval_seconds: 10 } } as never)).toBe(10000);
  });

  it("以秒为单位限制在 1–300 秒之间", () => {
    expect(clampInterval({ ...base, data: { interval_seconds: 1 } } as never)).toBe(1000);
    expect(clampInterval({ ...base, data: { interval_seconds: 600 } } as never)).toBe(300000);
  });
});
