import type { ReactNode } from "react";

import { InboxIcon } from "./Icons";

interface EmptyStateProps {
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  compact?: boolean;
}

export function EmptyState({
  title,
  description,
  action,
  compact = false,
}: EmptyStateProps) {
  return (
    <section
      className={compact ? "state-card state-compact" : "state-card"}
      role="status"
      aria-live="polite"
    >
      <span className="state-icon" aria-hidden="true">
        <InboxIcon />
      </span>
      <h2 className="state-title">{title}</h2>
      {description ? <p className="state-description">{description}</p> : null}
      {action ? <div className="state-action">{action}</div> : null}
    </section>
  );
}
