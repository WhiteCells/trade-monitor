import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { api } from "../../api/client";
import type { C2CQuote } from "../../api/types";
import { C2CPage } from "./C2CPage";

vi.mock("../../api/client", () => ({ api: { c2cQuotes: vi.fn() } }));

function quote(side: "buy" | "sell", price: string): C2CQuote {
  return {
    ad_id: `${side}-1`,
    side,
    merchant_side: side === "buy" ? "sell" : "buy",
    merchant: side === "buy" ? "商家甲" : "商家乙",
    price,
    available_amount: "1200",
    min_amount: "100",
    max_amount: "5000",
    payment_methods: ["aliPay"],
    completed_rate: 0.98,
    completed_orders: 12,
  };
}

function renderPage() {
  vi.mocked(api.c2cQuotes).mockResolvedValue({
    collected_at: "2026-12-11T00:00:00Z",
    base_currency: "USDT",
    quote_currency: "CNY",
    amount: null,
    payment_methods: [],
    matched_counts: { buy: 1, sell: 1 },
    quotes: { buy: [quote("buy", "7.25")], sell: [quote("sell", "7.31")] },
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/c2c"]}>
        <C2CPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("C2C 页面", () => {
  it("左侧展示买入报价，右侧展示卖出报价", async () => {
    renderPage();

    expect(await screen.findByText("买入 USDT")).toBeInTheDocument();
    expect(screen.getByText("卖出 USDT")).toBeInTheDocument();
    expect(screen.getByText("7.25")).toBeInTheDocument();
    expect(screen.getByText("7.31")).toBeInTheDocument();
    expect(screen.getByText("商家甲")).toBeInTheDocument();
    expect(screen.getByText("商家乙")).toBeInTheDocument();
    expect(screen.getAllByText("支付宝").length).toBeGreaterThan(0);
  });

  it("按金额和支付方式筛选时带上参数", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("买入 USDT");

    await user.selectOptions(screen.getByLabelText("支付方式"), "aliPay");
    await waitFor(() =>
      expect(api.c2cQuotes).toHaveBeenCalledWith(
        expect.objectContaining({ payment: "aliPay" }),
        expect.anything(),
      ),
    );

    await user.type(screen.getByLabelText("金额（CNY）"), "1000");
    await waitFor(() =>
      expect(api.c2cQuotes).toHaveBeenCalledWith(
        expect.objectContaining({ amount: "1000", payment: "aliPay" }),
        expect.anything(),
      ),
    );
  });

  it("金额为负数时提示并且不发起请求", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("买入 USDT");
    vi.mocked(api.c2cQuotes).mockClear();

    await user.type(screen.getByLabelText("金额（CNY）"), "-5");
    expect(await screen.findByRole("alert")).toHaveTextContent("金额需为正数");
    await waitFor(() =>
      expect(api.c2cQuotes).not.toHaveBeenCalledWith(
        expect.objectContaining({ amount: "-5" }),
        expect.anything(),
      ),
    );
  });
});
