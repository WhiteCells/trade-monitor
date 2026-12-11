import { useId, type ReactNode } from "react";

import { cx } from "../lib/cx";

interface PanelProps {
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
  flush?: boolean;
}

export function Panel({
  title,
  description,
  actions,
  children,
  className,
  bodyClassName,
  flush = false,
}: PanelProps) {
  const titleId = useId();
  return (
    <section className={cx("panel", className)} aria-labelledby={titleId}>
      <header className="panel-header">
        <div className="panel-heading">
          <h2 id={titleId}>{title}</h2>
          {description ? <p className="panel-description">{description}</p> : null}
        </div>
        {actions ? <div className="panel-actions">{actions}</div> : null}
      </header>
      <div className={cx("panel-body", flush && "panel-body-flush", bodyClassName)}>
        {children}
      </div>
    </section>
  );
}
