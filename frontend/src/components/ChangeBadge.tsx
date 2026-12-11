import { formatPercent, getChangeTone } from "../lib/format";
import { cx } from "../lib/cx";

interface ChangeBadgeProps {
  value: number | null | undefined;
  label?: string;
}

export function ChangeBadge({ value, label = "涨跌幅" }: ChangeBadgeProps) {
  const tone = getChangeTone(value);
  return (
    <span
      className={cx("change", `change-${tone}`)}
      aria-label={`${label} ${formatPercent(value)}`}
    >
      {formatPercent(value)}
    </span>
  );
}
