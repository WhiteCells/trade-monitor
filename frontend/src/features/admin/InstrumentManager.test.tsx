import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { api } from "../../api/client";
import { InstrumentManager } from "./InstrumentManager";

vi.mock("../../api/client", () => ({ api: { catalog: vi.fn() } }));

function renderManager(initialInstruments = ["BTC-USDT-SWAP", "RIVER-USDT-SWAP"]) {
  function Harness() {
    const [instruments, setInstruments] = useState(initialInstruments);
    return (
      <InstrumentManager
        instruments={instruments}
        maxInstruments={60}
        onChange={setInstruments}
      />
    );
  }

  return render(<Harness />);
}

describe("后台合约管理", () => {
  it("从搜索结果新增合约，并按币种筛选已配置列表", async () => {
    vi.mocked(api.catalog).mockResolvedValue([
      { inst_id: "ETH-USDT-SWAP", base_ccy: "ETH", quote_ccy: "USDT" },
    ]);
    const user = userEvent.setup();
    renderManager();

    await user.type(screen.getByRole("textbox", { name: "搜索 OKX 合约" }), "eth");
    await user.click(await screen.findByRole("button", { name: "添加 ETH-USDT-SWAP" }));

    const list = screen.getByRole("list", { name: "已配置合约" });
    expect(within(list).getByText("ETH-USDT-SWAP")).toBeInTheDocument();

    await user.type(screen.getByRole("textbox", { name: "搜索已配置合约" }), "river");
    expect(within(list).getByText("RIVER-USDT-SWAP")).toBeInTheDocument();
    expect(within(list).queryByText("BTC-USDT-SWAP")).not.toBeInTheDocument();
  });

  it("搜索 OKX 合约并一键添加", async () => {
    vi.mocked(api.catalog).mockResolvedValue([
      { inst_id: "SOL-USDT-SWAP", base_ccy: "SOL", quote_ccy: "USDT" },
    ]);
    const user = userEvent.setup();
    renderManager(["BTC-USDT-SWAP"]);

    await user.type(screen.getByRole("textbox", { name: "搜索 OKX 合约" }), "sol");
    await user.click(await screen.findByRole("button", { name: "添加 SOL-USDT-SWAP" }));

    const list = screen.getByRole("list", { name: "已配置合约" });
    expect(within(list).getByText("SOL-USDT-SWAP")).toBeInTheDocument();
  });

  it("编辑合约", async () => {
    const user = userEvent.setup();
    renderManager(["BTC-USDT-SWAP", "RIVER-USDT-SWAP"]);

    await user.click(screen.getByRole("button", { name: "编辑 RIVER-USDT-SWAP" }));
    const editor = screen.getByRole("textbox", { name: "编辑 RIVER-USDT-SWAP" });
    await user.clear(editor);
    await user.type(editor, "ETH-USDT-SWAP");
    await user.click(screen.getByRole("button", { name: "应用" }));

    const list = screen.getByRole("list", { name: "已配置合约" });
    expect(within(list).getByText("ETH-USDT-SWAP")).toBeInTheDocument();
    expect(within(list).queryByText("RIVER-USDT-SWAP")).not.toBeInTheDocument();
  });

  it("删除合约并保留最后一个合约", async () => {
    const user = userEvent.setup();
    renderManager(["BTC-USDT-SWAP", "RIVER-USDT-SWAP"]);

    const riverRow = screen.getAllByRole("listitem").find((row) =>
      within(row).queryByText("RIVER-USDT-SWAP"),
    );
    expect(riverRow).toBeDefined();
    await user.click(within(riverRow as HTMLElement).getByRole("button", { name: "删除 RIVER-USDT-SWAP" }));

    expect(within(screen.getByRole("list", { name: "已配置合约" }))
      .queryByText("RIVER-USDT-SWAP")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "删除 BTC-USDT-SWAP" })).toBeDisabled();
  });

  it("拒绝重复合约 ID", async () => {
    const user = userEvent.setup();
    renderManager();

    await user.click(screen.getByRole("button", { name: "编辑 RIVER-USDT-SWAP" }));
    const editor = screen.getByRole("textbox", { name: "编辑 RIVER-USDT-SWAP" });
    await user.clear(editor);
    await user.type(editor, "BTC-USDT-SWAP");
    await user.click(screen.getByRole("button", { name: "应用" }));

    expect(screen.getByRole("alert")).toHaveTextContent("该合约已在列表中");
    expect(screen.getByRole("textbox", { name: "编辑 RIVER-USDT-SWAP" }))
      .toHaveValue("BTC-USDT-SWAP");
  });
});
