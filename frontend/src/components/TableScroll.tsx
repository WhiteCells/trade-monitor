import type { ReactNode } from "react";

import { cx } from "../lib/cx";

interface TableScrollProps {
  label: string;
  children: ReactNode;
  className?: string;
}

/** 移动端横向滚动容器，可键盘聚焦后使用方向键滚动。 */
export function TableScroll({ label, children, className }: TableScrollProps) {
  return (
    <div
      className={cx("table-scroll", className)}
      role="region"
      aria-label={label}
      tabIndex={0}
    >
      {children}
    </div>
  );
}
