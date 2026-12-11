import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { EmptyState } from "./EmptyState";

describe("EmptyState", () => {
  it("展示标题、描述与操作按钮", () => {
    render(
      <EmptyState
        title="暂无行情数据"
        description="等待采集器写入。"
        action={<button type="button">刷新</button>}
      />,
    );

    expect(
      screen.getByRole("heading", { level: 2, name: "暂无行情数据" }),
    ).toBeInTheDocument();
    expect(screen.getByText("等待采集器写入。")).toBeInTheDocument();
    expect(screen.getByRole("status")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "刷新" })).toBeInTheDocument();
  });

  it("紧凑模式附加样式", () => {
    render(<EmptyState title="空" compact />);
    expect(screen.getByRole("status")).toHaveClass("state-compact");
  });
});
