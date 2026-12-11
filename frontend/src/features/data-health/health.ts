import type { DataHealthItem } from "../../api/types";
import { barSeconds } from "../../lib/constants";

export type LagSeverity = "ok" | "warn" | "danger";

/** 依据周期长度判断延迟：超过 3 个周期为异常，超过 1.5 个周期为延迟。 */
export function lagSeverity(item: DataHealthItem): LagSeverity {
  if (!item.ok) return "danger";
  if (item.last_ts === null) return "danger";
  if (item.lag_seconds === null) return "warn";
  const interval = barSeconds(item.bar);
  if (item.lag_seconds > interval * 3) return "danger";
  if (item.lag_seconds > interval * 1.5 || item.gaps > 0) return "warn";
  return "ok";
}

export function isDataHealthAbnormal(item: DataHealthItem): boolean {
  return lagSeverity(item) !== "ok";
}

export interface DataHealthSummary {
  total: number;
  healthy: number;
  abnormal: number;
  gaps: number;
  rows: number;
  missing: number;
  worstLag: number | null;
}

export function summarizeDataHealth(
  items: DataHealthItem[],
): DataHealthSummary {
  let healthy = 0;
  let abnormal = 0;
  let gaps = 0;
  let rows = 0;
  let missing = 0;
  let worstLag: number | null = null;

  for (const item of items) {
    if (isDataHealthAbnormal(item)) abnormal += 1;
    else healthy += 1;
    gaps += item.gaps;
    rows += item.rows;
    if (item.last_ts === null) missing += 1;
    if (
      item.lag_seconds !== null &&
      (worstLag === null || item.lag_seconds > worstLag)
    ) {
      worstLag = item.lag_seconds;
    }
  }

  return {
    total: items.length,
    healthy,
    abnormal,
    gaps,
    rows,
    missing,
    worstLag,
  };
}
