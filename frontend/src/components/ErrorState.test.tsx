import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ErrorState } from "./ErrorState";

describe("ErrorState", () => {
  it("展示错误详情并支持重试", async () => {
    const onRetry = vi.fn();
    const user = userEvent.setup();

    render(
      <ErrorState
        title="行情加载失败"
        error={new Error("无法连接到服务")}
        onRetry={onRetry}
        retryLabel="重新加载"
      />,
    );

    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByText(/无法连接到服务/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "重新加载" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("无重试回调时不渲染按钮", () => {
    render(<ErrorState message="只读错误" />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
