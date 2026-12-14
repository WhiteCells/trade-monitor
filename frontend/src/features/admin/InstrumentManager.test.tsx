import { createEvent, fireEvent, render, screen, within } from "@testing-library/react";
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

  it("拖动到目标行下半区时插到它后面", () => {
    renderManager(["BTC-USDT-SWAP", "RIVER-USDT-SWAP", "ETH-USDT-SWAP"]);

    const list = screen.getByRole("list", { name: "已配置合约" });
    const rows = within(list).getAllByRole("listitem");
    const [btcRow, , ethRow] = rows as [HTMLElement, HTMLElement, HTMLElement];
    const dataTransfer = { effectAllowed: "", dropEffect: "", setData: vi.fn(), getData: vi.fn() };
    // jsdom 没有布局，给一个固定 40px 高的矩形，让 30px 落在下半区。
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({
      top: 0, bottom: 40, height: 40, left: 0, right: 100, width: 100, x: 0, y: 0,
      toJSON: () => ({}),
    } as DOMRect);

    fireEvent.dragStart(btcRow, { dataTransfer });
    const dropEvent = createEvent.drop(ethRow, { dataTransfer });
    // jsdom 的 drag 事件不带坐标，补一个落在下半区的 clientY。
    Object.defineProperty(dropEvent, "clientY", { value: 30 });
    fireEvent(ethRow, dropEvent);

    const order = within(list).getAllByRole("listitem")
      .map((row) => row.textContent?.match(/[A-Z]+-USDT-SWAP/)?.[0]);
    expect(order).toEqual(["RIVER-USDT-SWAP", "ETH-USDT-SWAP", "BTC-USDT-SWAP"]);
  });

  it("拖到目标行上半区时插到它前面", () => {
    renderManager(["BTC-USDT-SWAP", "RIVER-USDT-SWAP", "ETH-USDT-SWAP"]);

    const list = screen.getByRole("list", { name: "已配置合约" });
    const [btcRow, , ethRow] = within(list).getAllByRole("listitem") as [
      HTMLElement, HTMLElement, HTMLElement,
    ];
    const dataTransfer = { effectAllowed: "", dropEffect: "", setData: vi.fn(), getData: vi.fn() };
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({
      top: 0, bottom: 40, height: 40, left: 0, right: 100, width: 100, x: 0, y: 0,
      toJSON: () => ({}),
    } as DOMRect);

    fireEvent.dragStart(ethRow, { dataTransfer });
    const dropEvent = createEvent.drop(btcRow, { dataTransfer });
    Object.defineProperty(dropEvent, "clientY", { value: 5 });
    fireEvent(btcRow, dropEvent);

    const order = within(list).getAllByRole("listitem")
      .map((row) => row.textContent?.match(/[A-Z]+-USDT-SWAP/)?.[0]);
    expect(order).toEqual(["ETH-USDT-SWAP", "BTC-USDT-SWAP", "RIVER-USDT-SWAP"]);
  });

  it("拖动手柄聚焦后可用方向键调整顺序", async () => {
    const user = userEvent.setup();
    renderManager(["BTC-USDT-SWAP", "RIVER-USDT-SWAP", "ETH-USDT-SWAP"]);

    const list = screen.getByRole("list", { name: "已配置合约" });
    const order = () => within(list).getAllByRole("listitem")
      .map((row) => row.textContent?.match(/[A-Z]+-USDT-SWAP/)?.[0]);

    await user.click(screen.getByRole("button", { name: "拖动排序 RIVER-USDT-SWAP" }));
    await user.keyboard("{ArrowUp}");
    expect(order()).toEqual(["RIVER-USDT-SWAP", "BTC-USDT-SWAP", "ETH-USDT-SWAP"]);

    await user.keyboard("{ArrowDown}");
    expect(order()).toEqual(["BTC-USDT-SWAP", "RIVER-USDT-SWAP", "ETH-USDT-SWAP"]);
  });

  it("筛选时与可见邻居交换，隐藏项保持相对位置", async () => {
    const user = userEvent.setup();
    renderManager(["ETH-USDT-SWAP", "BTC-USDT-SWAP", "ETC-USDT-SWAP"]);

    const filter = screen.getByRole("textbox", { name: "搜索已配置合约" });
    await user.type(filter, "ET");

    const list = screen.getByRole("list", { name: "已配置合约" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);

    await user.click(screen.getByRole("button", { name: "拖动排序 ETC-USDT-SWAP" }));
    await user.keyboard("{ArrowUp}");
    await user.clear(filter);

    const order = within(list).getAllByRole("listitem")
      .map((row) => row.textContent?.match(/[A-Z]+-USDT-SWAP/)?.[0]);
    expect(order).toEqual(["ETC-USDT-SWAP", "ETH-USDT-SWAP", "BTC-USDT-SWAP"]);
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
