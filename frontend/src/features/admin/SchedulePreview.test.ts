import { describe, expect, it } from "vitest";

import { effectiveInterval } from "./SchedulePreview";

describe("实际采集间隔", () => {
  it("秒级周期跟随设置的间隔", () => {
    expect(effectiveInterval("1m", 3)).toBe(3);
    expect(effectiveInterval("1m", 30)).toBe(30);
    expect(effectiveInterval("5m", 30)).toBe(30);
  });

  it("周期比设置更长时按周期计算", () => {
    expect(effectiveInterval("1H", 30)).toBe(60);
    expect(effectiveInterval("4H", 300)).toBe(300);
    expect(effectiveInterval("1D", 60)).toBe(1440);
  });

  it("未知周期退化为设置值", () => {
    expect(effectiveInterval("7m", 12)).toBe(12);
  });
});
