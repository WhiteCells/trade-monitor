import { describe, expect, it } from "vitest";

import type { DataHealthItem } from "../../api/types";
import {
  isDataHealthAbnormal,
  lagSeverity,
  summarizeDataHealth,
} from "./health";

function item(overrides: Partial<DataHealthItem>): DataHealthItem {
  return {
    inst_id: "BTC-USDT-SWAP",
    bar: "1m",
    rows: 300,
    last_ts: "2026-01-01T12:00:00.000Z",
    lag_seconds: 30,
    gaps: 0,
    ok: true,
    ...overrides,
  };
}

describe("lagSeverity", () => {
  it("正常延迟为 ok", () => {
    expect(lagSeverity(item({}))).toBe("ok");
  });

  it("超过 1.5 个周期标记延迟", () => {
    expect(lagSeverity(item({ lag_seconds: 120 }))).toBe("warn");
  });

  it("超过 3 个周期或 ok=false 标记异常", () => {
    expect(lagSeverity(item({ lag_seconds: 200 }))).toBe("danger");
    expect(lagSeverity(item({ ok: false }))).toBe("danger");
    expect(lagSeverity(item({ last_ts: null, lag_seconds: null }))).toBe(
      "danger",
    );
  });

  it("缺口会使正常项变为延迟", () => {
    expect(lagSeverity(item({ gaps: 2 }))).toBe("warn");
    expect(isDataHealthAbnormal(item({ gaps: 2 }))).toBe(true);
  });

  it("长周期按自身周期长度判断", () => {
    expect(
      lagSeverity(
        item({
          bar: "1M",
          lag_seconds: 40 * 24 * 3_600,
        }),
      ),
    ).toBe("ok");
  });
});

describe("summarizeDataHealth", () => {
  it("汇总健康、异常、缺口与最差延迟", () => {
    const summary = summarizeDataHealth([
      item({ rows: 300 }),
      item({ inst_id: "ETH-USDT-SWAP", lag_seconds: 200, gaps: 2 }),
      item({
        inst_id: "SOL-USDT-SWAP",
        last_ts: null,
        lag_seconds: null,
        rows: 0,
        ok: false,
      }),
    ]);

    expect(summary).toMatchObject({
      total: 3,
      healthy: 1,
      abnormal: 2,
      gaps: 2,
      rows: 600,
      missing: 1,
      worstLag: 200,
    });
  });

  it("空列表返回零值", () => {
    expect(summarizeDataHealth([])).toEqual({
      total: 0,
      healthy: 0,
      abnormal: 0,
      gaps: 0,
      rows: 0,
      missing: 0,
      worstLag: null,
    });
  });
});
