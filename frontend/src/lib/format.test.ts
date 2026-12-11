import { describe, expect, it } from "vitest";

import {
  formatCompactNumber,
  formatDateTime,
  formatDuration,
  formatFreshness,
  formatPercent,
  formatPrice,
  formatRelativeTime,
  getChangeTone,
  normalizeTimestamp,
  toTimestamp,
} from "./format";

describe("formatPrice", () => {
  it("按价格量级选择小数位并添加千分位", () => {
    expect(formatPrice(65_000)).toBe("65,000.00");
    expect(formatPrice(123.456)).toBe("123.456");
    expect(formatPrice(1.2)).toBe("1.20");
    expect(formatPrice(0.000123)).toBe("0.000123");
    expect(formatPrice(0)).toBe("0.00");
  });

  it("空值与非法值统一显示破折号", () => {
    expect(formatPrice(null)).toBe("—");
    expect(formatPrice(undefined)).toBe("—");
    expect(formatPrice(Number.NaN)).toBe("—");
  });
});

describe("formatPercent", () => {
  it("默认带正负号并保留两位小数", () => {
    expect(formatPercent(2.345)).toBe("+2.35%");
    expect(formatPercent(-1.2)).toBe("-1.20%");
    expect(formatPercent(0)).toBe("0.00%");
    expect(formatPercent(null)).toBe("—");
  });

  it("可关闭正号并调整精度", () => {
    expect(formatPercent(1.2345, { signed: false, digits: 2 })).toBe("1.23%");
    expect(formatPercent(-0.0001, { digits: 4 })).toBe("-0.0001%");
  });
});

describe("formatCompactNumber", () => {
  it("使用中文万/亿单位", () => {
    expect(formatCompactNumber(123_456)).toBe("12.35 万");
    expect(formatCompactNumber(100_000_000)).toBe("1 亿");
    expect(formatCompactNumber(1_234)).toBe("1,234");
    expect(formatCompactNumber(12.5)).toBe("12.5");
  });
});

describe("formatDuration", () => {
  it("输出中文时长并支持紧凑模式", () => {
    expect(formatDuration(45)).toBe("45 秒");
    expect(formatDuration(90)).toBe("1 分 30 秒");
    expect(formatDuration(3_600)).toBe("1 小时");
    expect(formatDuration(90_000)).toBe("1 天 1 小时");
    expect(formatDuration(90, true)).toBe("1分30秒");
    expect(formatDuration(null)).toBe("—");
  });
});

describe("时间格式化", () => {
  const now = Date.UTC(2026, 0, 1, 12, 0, 0);

  it("接受 ISO 字符串以及秒/毫秒时间戳", () => {
    expect(toTimestamp("2026-01-01T12:00:00.000Z")).toBe(now);
    expect(toTimestamp(1_767_268_800)).toBe(1_767_268_800_000);
    expect(toTimestamp(1_767_268_800_000)).toBe(1_767_268_800_000);
    expect(toTimestamp(null)).toBeNull();
    expect(toTimestamp("not-a-date")).toBeNull();
  });

  it("相对时间按区间返回中文描述", () => {
    expect(formatRelativeTime(now - 5_000, now)).toBe("刚刚");
    expect(formatRelativeTime(now - 30_000, now)).toBe("30 秒前");
    expect(formatRelativeTime(now - 5 * 60_000, now)).toBe("5 分钟前");
    expect(formatRelativeTime(now - 3 * 3_600_000, now)).toBe("3 小时前");
    expect(formatRelativeTime(now - 2 * 86_400_000, now)).toBe("2 天前");
    expect(formatRelativeTime(now - 60 * 86_400_000, now)).toMatch(
      /^\d{4}-\d{2}-\d{2} /,
    );
    expect(formatRelativeTime(null, now)).toBe("—");
  });

  it("绝对时间格式固定为 YYYY-MM-DD HH:mm:ss", () => {
    expect(formatDateTime(now)).toMatch(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/);
    expect(formatDateTime("bad")).toBe("—");
  });

  it("新鲜度与涨跌色调", () => {
    expect(formatFreshness(8)).toBe("刚刚");
    expect(formatFreshness(120)).toBe("2分钟前");
    expect(formatFreshness(null)).toBe("—");
    expect(getChangeTone(1.2)).toBe("up");
    expect(getChangeTone(-1.2)).toBe("down");
    expect(getChangeTone(0)).toBe("flat");
    expect(getChangeTone(null)).toBe("flat");
    expect(normalizeTimestamp(1_767_268_800_000)).toBe(1_767_268_800);
    expect(normalizeTimestamp(1_767_268_800)).toBe(1_767_268_800);
  });
});
