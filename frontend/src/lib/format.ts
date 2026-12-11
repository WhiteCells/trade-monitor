/** 所有数字、时间格式化集中在此，保证全站展示一致。 */

const PRICE_FORMATTERS = new Map<string, Intl.NumberFormat>();

export function isFiniteNumber(
  value: number | null | undefined,
): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function priceFormatter(minimumFractionDigits: number, maximumFractionDigits: number) {
  const key = `${minimumFractionDigits}:${maximumFractionDigits}`;
  const cached = PRICE_FORMATTERS.get(key);
  if (cached) return cached;
  const formatter = new Intl.NumberFormat("zh-CN", {
    minimumFractionDigits,
    maximumFractionDigits,
  });
  PRICE_FORMATTERS.set(key, formatter);
  return formatter;
}

/** 按价格量级自动选择小数位：BTC 2 位，小币种最多 6 位。 */
export function formatPrice(
  value: number | null | undefined,
  options: { decimals?: number } = {},
): string {
  if (!isFiniteNumber(value)) return "—";
  const abs = Math.abs(value);
  const decimals =
    options.decimals ??
    (abs === 0 ? 2 : abs >= 1_000 ? 2 : abs >= 1 ? 3 : abs >= 0.01 ? 5 : 6);
  const minimum = abs >= 1 ? Math.min(2, decimals) : decimals;
  return priceFormatter(minimum, decimals).format(value);
}

/** 百分比接口字段本身已是百分数（2.5 表示 2.5%）。 */
export function formatPercent(
  value: number | null | undefined,
  options: { digits?: number; signed?: boolean } = {},
): string {
  if (!isFiniteNumber(value)) return "—";
  const digits = options.digits ?? 2;
  const signed = options.signed ?? true;
  const formatter = new Intl.NumberFormat("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
    useGrouping: false,
  });
  if (value === 0) return `${formatter.format(0)}%`;
  const sign = value > 0 ? (signed ? "+" : "") : "-";
  return `${sign}${formatter.format(Math.abs(value))}%`;
}

export function formatRatio(
  value: number | null | undefined,
  digits = 2,
): string {
  if (!isFiniteNumber(value)) return "—";
  return new Intl.NumberFormat("zh-CN", {
    minimumFractionDigits: 0,
    maximumFractionDigits: digits,
  }).format(value);
}

function stripTrailingZeros(text: string): string {
  return text.replace(/\.0+$/, "").replace(/(\.\d*?)0+$/, "$1");
}

/** 成交量使用中文万/亿单位，避免长数字挤爆表格。 */
export function formatCompactNumber(
  value: number | null | undefined,
  digits = 2,
): string {
  if (!isFiniteNumber(value)) return "—";
  const abs = Math.abs(value);
  if (abs >= 100_000_000) {
    return `${stripTrailingZeros((value / 100_000_000).toFixed(digits))} 亿`;
  }
  if (abs >= 10_000) {
    return `${stripTrailingZeros((value / 10_000).toFixed(digits))} 万`;
  }
  if (abs >= 1_000) {
    return new Intl.NumberFormat("zh-CN", {
      maximumFractionDigits: 0,
    }).format(value);
  }
  return stripTrailingZeros(value.toFixed(digits));
}

/** 金额/数量，千分位固定 2 位。 */
export function formatAmount(value: number | null | undefined): string {
  if (!isFiniteNumber(value)) return "—";
  return new Intl.NumberFormat("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value);
}

export function formatInteger(value: number | null | undefined): string {
  if (!isFiniteNumber(value)) return "—";
  return new Intl.NumberFormat("zh-CN", {
    maximumFractionDigits: 0,
  }).format(value);
}

export type TimeInput = string | number | Date | null | undefined;

/** 接受 ISO 字符串、毫秒/秒时间戳，统一得到毫秒。 */
export function toTimestamp(value: TimeInput): number | null {
  if (value === null || value === undefined || value === "") return null;
  if (value instanceof Date) {
    const time = value.getTime();
    return Number.isFinite(time) ? time : null;
  }
  if (typeof value === "number") {
    if (!Number.isFinite(value)) return null;
    return value < 1e12 ? value * 1000 : value;
  }
  const trimmed = value.trim();
  if (!trimmed) return null;
  if (/^\d+(?:\.\d+)?$/.test(trimmed)) {
    const numeric = Number(trimmed);
    return numeric < 1e12 ? numeric * 1000 : numeric;
  }
  const parsed = Date.parse(trimmed);
  return Number.isNaN(parsed) ? null : parsed;
}

const pad = (value: number) => String(value).padStart(2, "0");

/** 本地时间 YYYY-MM-DD HH:mm:ss。 */
export function formatDateTime(value: TimeInput): string {
  const timestamp = toTimestamp(value);
  if (timestamp === null) return "—";
  const date = new Date(timestamp);
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

export function formatDate(value: TimeInput): string {
  const timestamp = toTimestamp(value);
  if (timestamp === null) return "—";
  const date = new Date(timestamp);
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/** 相对时间：刚刚 / N 分钟前 / N 小时前 / N 天前，超过 30 天显示绝对时间。 */
export function formatRelativeTime(
  value: TimeInput,
  now: number = Date.now(),
): string {
  const timestamp = toTimestamp(value);
  if (timestamp === null) return "—";
  const diff = now - timestamp;
  if (diff < 10_000) return "刚刚";
  if (diff < 60_000) return `${Math.floor(diff / 1_000)} 秒前`;
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)} 分钟前`;
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)} 小时前`;
  if (diff < 30 * 86_400_000) return `${Math.floor(diff / 86_400_000)} 天前`;
  return formatDateTime(timestamp);
}

/** 秒数转中文时长。 */
export function formatDuration(
  seconds: number | null | undefined,
  compact = false,
): string {
  if (!isFiniteNumber(seconds)) return "—";
  const total = Math.max(0, Math.round(seconds));
  const unit = compact ? "" : " ";
  if (total < 60) return `${total}${unit}秒`;
  if (total < 3_600) {
    const minutes = Math.floor(total / 60);
    const rest = total % 60;
    return rest === 0
      ? `${minutes}${unit}分钟`
      : `${minutes}${unit}分${unit}${rest}${unit}秒`;
  }
  if (total < 86_400) {
    const hours = Math.floor(total / 3_600);
    const minutes = Math.floor((total % 3_600) / 60);
    return minutes === 0
      ? `${hours}${unit}小时`
      : `${hours}${unit}小时${unit}${minutes}${unit}分`;
  }
  const days = Math.floor(total / 86_400);
  const hours = Math.floor((total % 86_400) / 3_600);
  return hours === 0
    ? `${days}${unit}天`
    : `${days}${unit}天${unit}${hours}${unit}小时`;
}

/** 数据新鲜度：小于 15 秒视为实时。 */
export function formatFreshness(
  seconds: number | null | undefined,
): string {
  if (!isFiniteNumber(seconds)) return "—";
  if (seconds < 0) return "—";
  if (seconds < 15) return "刚刚";
  return `${formatDuration(seconds, true)}前`;
}

export function formatLag(seconds: number | null | undefined): string {
  if (!isFiniteNumber(seconds)) return "—";
  return formatDuration(seconds, true);
}

export type ChangeTone = "up" | "down" | "flat";

export function getChangeTone(value: number | null | undefined): ChangeTone {
  if (!isFiniteNumber(value) || value === 0) return "flat";
  return value > 0 ? "up" : "down";
}

/** 交易日历/时间戳的原始秒值，用于图表。 */
export function normalizeTimestamp(value: number): number {
  return value > 1e12 ? Math.floor(value / 1000) : Math.floor(value);
}
