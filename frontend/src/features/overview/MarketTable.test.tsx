import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { InstrumentSummary } from "../../api/types";
import { MarketTable } from "./MarketTable";

const row: InstrumentSummary = {
  inst_id: "BTC-USDT-SWAP",
  price: 65_000,
  change_24h_pct: 2.35,
  change_1d_pct: -1.08,
  high_24h: 66_000,
  low_24h: 63_000,
  volume_24h: 1_234_567,
  rsi: 58.2,
  atr_pct: 1.8,
  funding_rate: -0.0001331,
  updated_at: "2026-01-01T12:00:00.000Z",
  freshness_seconds: 8,
  stale: false,
};

function renderTable(rows: InstrumentSummary[]) {
  return render(
    <MemoryRouter initialEntries={["/"]}>
      <Routes>
        <Route path="/" element={<MarketTable rows={rows} />} />
        <Route path="/markets/:instId" element={<div>详情页面</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("MarketTable", () => {
  it("无数据时展示空状态", () => {
    renderTable([]);

    expect(screen.getByText("暂无行情数据")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("渲染行情字段", () => {
    renderTable([row]);

    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "BTC-USDT-SWAP" })).toHaveAttribute(
      "href",
      "/markets/BTC-USDT-SWAP",
    );
    expect(screen.getByText("65,000.00")).toBeInTheDocument();
    expect(screen.getByText("+2.35%")).toBeInTheDocument();
    expect(screen.getByText("-1.08%")).toBeInTheDocument();
    expect(screen.getByText("-0.0133%")).toBeInTheDocument();
    expect(screen.getByText("刚刚")).toBeInTheDocument();
    expect(screen.getByText("实时快照")).toBeInTheDocument();
  });

  it("标记过期数据", () => {
    renderTable([
      {
        ...row,
        stale: true,
        freshness_seconds: 900,
        updated_at: null,
      },
    ]);

    expect(screen.getByText("数据过期")).toBeInTheDocument();
    expect(screen.getByText("15分钟前")).toBeInTheDocument();
  });

  it("点击标的链接进入详情", async () => {
    const user = userEvent.setup();
    renderTable([row]);

    await user.click(screen.getByRole("link", { name: "BTC-USDT-SWAP" }));

    expect(screen.getByText("详情页面")).toBeInTheDocument();
  });
});
