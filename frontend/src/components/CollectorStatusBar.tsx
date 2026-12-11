import type { CollectorStatus } from "../api/types";
import { cx } from "../lib/cx";
import { formatInteger } from "../lib/format";
import { AlertIcon } from "./Icons";
import { RelativeTime } from "./RelativeTime";
import { StatusDot, type StatusTone } from "./StatusDot";

interface CollectorStatusBarProps {
  collector: CollectorStatus;
}

function collectorTone(collector: CollectorStatus): {
  tone: StatusTone;
  label: string;
} {
  if (!collector.enabled) return { tone: "offline", label: "已禁用" };
  if (collector.last_error) return { tone: "warning", label: "异常" };
  if (collector.running) return { tone: "online", label: "运行中" };
  return { tone: "pending", label: "待命" };
}

export function CollectorStatusBar({ collector }: CollectorStatusBarProps) {
  const { tone, label } = collectorTone(collector);
  return (
    <section
      className={cx("collector-bar", collector.last_error && "has-error")}
      aria-label="采集器状态"
    >
      <div className="collector-main">
        <StatusDot tone={tone} pulse={collector.running} />
        <div className="collector-copy">
          <p className="collector-title">
            采集器 <span className={`tone-${tone}`}>{label}</span>
          </p>
          <p className="collector-sub">
            最近运行：<RelativeTime value={collector.last_run_at} fallback="尚未运行" />
          </p>
        </div>
      </div>

      <dl className="collector-meta">
        <div>
          <dt>覆盖标的</dt>
          <dd>{formatInteger(collector.instruments)}</dd>
        </div>
        <div>
          <dt>最近写入</dt>
          <dd>{formatInteger(collector.last_written)} 根</dd>
        </div>
        <div>
          <dt>当前周期</dt>
          <dd>{collector.bar ?? "—"}</dd>
        </div>
        <div>
          <dt>连续失败</dt>
          <dd className={collector.consecutive_failures > 0 ? "text-danger" : undefined}>
            {formatInteger(collector.consecutive_failures)}
          </dd>
        </div>
      </dl>

      {collector.last_error ? (
        <p className="collector-error" role="alert">
          <AlertIcon />
          <span>{collector.last_error}</span>
        </p>
      ) : null}
    </section>
  );
}
