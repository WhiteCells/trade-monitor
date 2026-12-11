import { useHealth } from "../api/queries";
import { cx } from "../lib/cx";
import { StatusDot, type StatusTone } from "./StatusDot";

/** 顶栏连接状态：健康检查失败即视为离线，便于发现后端未启动。 */
export function ConnectionStatus() {
  const { data, error, isPending, isError } = useHealth();

  let tone: StatusTone = "pending";
  let label = "连接中";
  let title = "正在检查后端连接…";

  if (isError) {
    tone = "offline";
    label = "离线";
    title = error instanceof Error ? error.message : "无法连接后端服务";
  } else if (data && !isPending) {
    const healthy = data.status.toLowerCase() === "ok";
    tone = healthy ? "online" : "warning";
    label = healthy ? "在线" : "服务异常";
    title = `运行 ${Math.floor(data.uptime_seconds)} 秒`;
  }

  return (
    <div
      className={cx("connection", `connection-${tone}`)}
      role="status"
      aria-live="polite"
      title={title}
    >
      <StatusDot tone={tone} pulse={tone === "pending"} />
      <span className="connection-label">{label}</span>
    </div>
  );
}
