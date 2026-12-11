import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { NumberInput } from "./NumberInput";

function Harness({ integer = false, initial = 1, onChange }: {
  integer?: boolean; initial?: number; onChange?: (value: number | null) => void;
}) {
  const [value, setValue] = useState<number | null>(initial);
  return (
    <NumberInput value={value} integer={integer} min={1} max={300}
      ariaLabel="数量"
      onChange={(next) => { setValue(next); onChange?.(next); }} />
  );
}

describe("NumberInput", () => {
  it("可以清空输入框（不会被改写成 0）", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const input = screen.getByRole("textbox", { name: "数量" });

    await user.clear(input);
    expect(input).toHaveValue("");
  });

  it("允许输入小数", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<Harness integer={false} initial={1} onChange={onChange} />);
    const input = screen.getByRole("textbox", { name: "数量" });

    await user.clear(input);
    await user.type(input, "1.25");
    expect(input).toHaveValue("1.25");
    expect(onChange).toHaveBeenLastCalledWith(1.25);
  });

  it("失焦时取整并夹到范围内", async () => {
    const user = userEvent.setup();
    render(<Harness integer initial={1} />);
    const input = screen.getByRole("textbox", { name: "数量" });

    await user.clear(input);
    await user.type(input, "0");
    await user.tab();
    expect(input).toHaveValue("1");
  });
});
