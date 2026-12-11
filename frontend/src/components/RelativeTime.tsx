import { formatDateTime, formatRelativeTime, toTimestamp } from "../lib/format";

interface RelativeTimeProps {
  value: string | number | null | undefined;
  fallback?: string;
}

export function RelativeTime({ value, fallback = "—" }: RelativeTimeProps) {
  const timestamp = toTimestamp(value);
  if (timestamp === null) return <span className="text-muted">{fallback}</span>;
  return (
    <time dateTime={new Date(timestamp).toISOString()} title={formatDateTime(timestamp)}>
      {formatRelativeTime(timestamp)}
    </time>
  );
}
