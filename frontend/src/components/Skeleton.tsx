import { cx } from "../lib/cx";

interface SkeletonProps {
  width?: string;
  height?: string;
  className?: string;
}

export function Skeleton({ width, height, className }: SkeletonProps) {
  return (
    <span
      className={cx("skeleton", className)}
      style={{ width, height }}
      aria-hidden="true"
    />
  );
}

interface TableSkeletonProps {
  rows?: number;
  columns?: number;
  label?: string;
}

export function TableSkeleton({
  rows = 6,
  columns = 6,
  label = "正在加载数据",
}: TableSkeletonProps) {
  return (
    <div className="table-skeleton" role="status" aria-label={label}>
      <span className="sr-only">{label}…</span>
      <div
        className="table-skeleton-row table-skeleton-head"
        style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}
      >
        {Array.from({ length: columns }, (_, index) => (
          <Skeleton key={`head-${index}`} height="0.7rem" width="60%" />
        ))}
      </div>
      {Array.from({ length: rows }, (_, rowIndex) => (
        <div
          key={`row-${rowIndex}`}
          className="table-skeleton-row"
          style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}
        >
          {Array.from({ length: columns }, (_, columnIndex) => (
            <Skeleton
              key={`cell-${rowIndex}-${columnIndex}`}
              height="0.8rem"
              width={columnIndex === 0 ? "70%" : "45%"}
            />
          ))}
        </div>
      ))}
    </div>
  );
}
