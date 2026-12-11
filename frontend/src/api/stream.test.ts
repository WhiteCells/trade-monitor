import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { parseOverview, useOverviewStream } from "./stream";

class FakeSource {
  static last: FakeSource | null = null;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;

  constructor(readonly url: string) {
    FakeSource.last = this;
  }

  close() {
    this.closed = true;
  }
}

const payload = {
  generated_at: "2026-12-11T00:00:00Z",
  instruments: [],
  summary: { total: 0, long: 0, short: 0, neutral: 0, stale: 0 },
  collector: { enabled: true, running: true },
};

describe("useOverviewStream", () => {
  beforeEach(() => {
    vi.stubGlobal("EventSource", FakeSource);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("订阅 /stream/overview 并把推送写入 data", () => {
    const { result } = renderHook(() => useOverviewStream());
    expect(FakeSource.last?.url).toContain("/stream/overview");
    expect(result.current.isPending).toBe(true);

    act(() => {
      FakeSource.last?.onmessage?.({ data: JSON.stringify(payload) });
    });

    expect(result.current.isPending).toBe(false);
    expect(result.current.data?.summary.total).toBe(0);
    expect(result.current.error).toBeUndefined();
  });

  it("断线时保留上一帧并提示重连", () => {
    const { result } = renderHook(() => useOverviewStream());
    act(() => {
      FakeSource.last?.onmessage?.({ data: JSON.stringify(payload) });
    });
    act(() => {
      FakeSource.last?.onerror?.();
    });
    expect(result.current.data).toBeDefined();
    expect(result.current.isError).toBe(true);
    expect(String(result.current.error)).toContain("重连");
  });
});

describe("parseOverview", () => {
  it("拒绝格式异常的帧", () => {
    expect(() => parseOverview('{"instruments":3}')).toThrow();
  });
});
