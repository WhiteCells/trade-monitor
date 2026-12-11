/** Minimum seconds between fetches for a timeframe (its candle length). */
const BAR_FLOOR: Record<string, number> = {
  "1m": 1,
  "3m": 3,
  "5m": 5,
  "15m": 15,
  "30m": 30,
  "1H": 60,
  "2H": 120,
  "4H": 240,
  "6H": 360,
  "12H": 720,
  "1D": 1440,
  "1W": 10080,
  "1M": 43200,
  "1Y": 525600,
};

export function effectiveInterval(bar: string, interval: number): number {
  return Math.max(interval, BAR_FLOOR[bar] ?? 1);
}

function human(seconds: number): string {
  if (seconds < 60) return `${seconds}s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} 分钟`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)} 小时`;
  return `${Math.round(seconds / 86400)} 天`;
}

interface SchedulePreviewProps {
  interval: number;
  bars: string[];
}

/** Show the real per-timeframe fetch cadence before saving. */
export function SchedulePreview({ interval, bars }: SchedulePreviewProps) {
  if (bars.length === 0) return null;
  return (
    <div className="schedule-preview" aria-live="polite">
      <span className="field-label">实际采集节奏</span>
      <ul>
        {bars.map((bar) => {
          const seconds = effectiveInterval(bar, interval);
          const limited = seconds > interval;
          return (
            <li key={bar} className={limited ? "is-limited" : undefined}>
              <span className="mono">{bar}</span>
              <span>每 {human(seconds)}</span>
              {limited ? <span className="chip">受周期限制</span> : null}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
