import type { ReactNode } from "react";

import { getErrorMessage } from "../lib/errors";
import { AlertIcon } from "./Icons";

interface ErrorStateProps {
  title?: string;
  error?: unknown;
  message?: ReactNode;
  onRetry?: () => void;
  retryLabel?: string;
  compact?: boolean;
}

export function ErrorState({
  title = "加载失败",
  error,
  message,
  onRetry,
  retryLabel = "重试",
  compact = false,
}: ErrorStateProps) {
  const detail = message ?? (error !== undefined ? getErrorMessage(error) : null);
  return (
    <section
      className={compact ? "state-card state-error state-compact" : "state-card state-error"}
      role="alert"
    >
      <span className="state-icon state-icon-danger" aria-hidden="true">
        <AlertIcon />
      </span>
      <h2 className="state-title">{title}</h2>
      {detail ? <p className="state-description">{detail}</p> : null}
      {onRetry ? (
        <div className="state-action">
          <button type="button" className="btn btn-primary" onClick={onRetry}>
            {retryLabel}
          </button>
        </div>
      ) : null}
    </section>
  );
}
