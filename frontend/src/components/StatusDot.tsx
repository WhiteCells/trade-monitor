import { cx } from "../lib/cx";

export type StatusTone = "online" | "offline" | "pending" | "warning";

interface StatusDotProps {
  tone: StatusTone;
  pulse?: boolean;
}

export function StatusDot({ tone, pulse = false }: StatusDotProps) {
  return (
    <span
      className={cx("status-dot", `status-dot-${tone}`, pulse && "is-pulsing")}
      aria-hidden="true"
    />
  );
}
