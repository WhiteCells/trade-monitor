import type { FeatureRow } from "../api/types";

/** K 线图支持的周期。 */
export const CHART_BARS = ["1m", "5m", "15m", "1H", "4H", "1D"] as const;
export type ChartBar = (typeof CHART_BARS)[number];

/** 后端特征表返回的 9 个周期。 */
export const FEATURE_BARS = [
  "1m",
  "5m",
  "15m",
  "1H",
  "4H",
  "1D",
  "1W",
  "1M",
  "1Y",
] as const;

export const DEFAULT_CHART_BAR: ChartBar = "1H";
export const CANDLE_LIMIT = 300;

export const BAR_LABELS: Record<string, string> = {
  "1m": "1 分钟",
  "3m": "3 分钟",
  "5m": "5 分钟",
  "15m": "15 分钟",
  "30m": "30 分钟",
  "1H": "1 小时",
  "2H": "2 小时",
  "4H": "4 小时",
  "1D": "1 天",
  "1W": "1 周",
  "1M": "1 月",
  "1Y": "1 年",
};

const BAR_SECONDS: Record<string, number> = {
  "1m": 60,
  "3m": 180,
  "5m": 300,
  "15m": 900,
  "30m": 1_800,
  "1H": 3_600,
  "2H": 7_200,
  "4H": 14_400,
  "1D": 86_400,
  "1W": 604_800,
  "1M": 2_592_000,
  "1Y": 31_536_000,
};

export function isChartBar(value: unknown): value is ChartBar {
  return (
    typeof value === "string" &&
    (CHART_BARS as readonly string[]).includes(value)
  );
}

export function barLabel(bar: string): string {
  return BAR_LABELS[bar] ?? bar;
}

export function barSeconds(bar: string): number {
  return BAR_SECONDS[bar] ?? 60;
}

/** 按 9 个周期排序，未知周期排在末尾，保证表格顺序稳定。 */
export function sortFeatureRows(rows: FeatureRow[]): FeatureRow[] {
  const order = new Map<string, number>(
    FEATURE_BARS.map((bar, index) => [bar, index]),
  );
  return [...rows].sort(
    (a, b) => (order.get(a.bar) ?? 999) - (order.get(b.bar) ?? 999),
  );
}
