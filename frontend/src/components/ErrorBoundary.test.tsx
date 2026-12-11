import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ErrorBoundary } from "./ErrorBoundary";

function Bomb(): never {
  throw new Error("渲染炸弹");
}

describe("ErrorBoundary", () => {
  it("捕获子组件异常并展示降级界面", () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});

    render(
      <ErrorBoundary>
        <Bomb />
      </ErrorBoundary>,
    );

    expect(
      screen.getByRole("heading", { name: "页面出现异常" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/渲染炸弹/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "重新渲染" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "返回总览" })).toHaveAttribute(
      "href",
      "/",
    );

    spy.mockRestore();
  });

  it("resetKey 变化后自动恢复渲染", () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    const { rerender } = render(
      <ErrorBoundary resetKey="a">
        <Bomb />
      </ErrorBoundary>,
    );

    expect(screen.getByText("页面出现异常")).toBeInTheDocument();

    rerender(
      <ErrorBoundary resetKey="b">
        <div>已恢复</div>
      </ErrorBoundary>,
    );

    expect(screen.getByText("已恢复")).toBeInTheDocument();
    spy.mockRestore();
  });
});
