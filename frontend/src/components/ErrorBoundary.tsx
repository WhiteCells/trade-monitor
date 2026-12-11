import { Component, type ErrorInfo, type ReactNode } from "react";

import { getErrorMessage } from "../lib/errors";
import { AlertIcon } from "./Icons";

interface ErrorBoundaryProps {
  children: ReactNode;
  resetKey?: string;
}

interface ErrorBoundaryState {
  error: Error | null;
}

/** 全局错误边界：单页渲染异常时保留导航并可恢复。 */
export class ErrorBoundary extends Component<
  ErrorBoundaryProps,
  ErrorBoundaryState
> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("[ErrorBoundary] 页面渲染失败", error, info.componentStack);
  }

  componentDidUpdate(previous: ErrorBoundaryProps): void {
    if (previous.resetKey !== this.props.resetKey && this.state.error) {
      this.setState({ error: null });
    }
  }

  private handleReset = (): void => {
    this.setState({ error: null });
  };

  render(): ReactNode {
    const { error } = this.state;
    if (!error) return this.props.children;

    return (
      <div className="state-card state-error error-boundary" role="alert">
        <span className="state-icon state-icon-danger" aria-hidden="true">
          <AlertIcon />
        </span>
        <h2 className="state-title">页面出现异常</h2>
        <p className="state-description">
          {getErrorMessage(error)}。你可以重试当前页面，或返回总览。
        </p>
        <div className="state-action state-action-row">
          <button type="button" className="btn btn-primary" onClick={this.handleReset}>
            重新渲染
          </button>
          <a className="btn btn-ghost" href="/">
            返回总览
          </a>
        </div>
      </div>
    );
  }
}
