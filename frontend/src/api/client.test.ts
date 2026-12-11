import { afterEach, describe, expect, it, vi } from "vitest";

import { API_BASE_URL, ApiError, api, apiRequest, extractDetail } from "./client";

function jsonResponse(
  body: unknown,
  init: { status?: number; statusText?: string } = {},
): Response {
  const status = init.status ?? 200;
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: init.statusText ?? "OK",
    json: async () => body,
    text: async () => JSON.stringify(body),
  } as Response;
}

function hangingFetch(): typeof fetch {
  return vi.fn((_input: RequestInfo | URL, init?: RequestInit) => {
    return new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener("abort", () => {
        reject(new DOMException("Aborted", "AbortError"));
      });
    });
  }) as typeof fetch;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("extractDetail", () => {
  it("解析 FastAPI 的字符串与校验数组 detail", () => {
    expect(extractDetail({ detail: "采集器未启动" })).toBe("采集器未启动");
    expect(
      extractDetail({
        detail: [{ msg: "bar 非法" }, { msg: "limit 超限" }],
      }),
    ).toBe("bar 非法；limit 超限");
    expect(extractDetail({ detail: { code: 42 } })).toBe('{"code":42}');
    expect(extractDetail(null)).toBeNull();
  });
});

describe("apiRequest", () => {
  it("使用 /api/v1 基础路径并返回 JSON", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({ status: "ok", version: "1.0.0" }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await api.health();

    expect(result).toEqual({ status: "ok", version: "1.0.0" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledWith(
      `${API_BASE_URL}/health`,
      expect.objectContaining({
        method: "GET",
        headers: { Accept: "application/json" },
      }),
    );
  });

  it("正确拼接行情 K 线查询参数", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({ inst_id: "BTC-USDT-SWAP", bar: "1H", candles: [] }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await api.candles("BTC-USDT-SWAP", "1H", 120);

    expect(fetchMock.mock.calls[0]?.[0]).toBe(
      `${API_BASE_URL}/market/instruments/BTC-USDT-SWAP/candles?bar=1H&limit=120`,
    );
  });

  it("非 2xx 响应解析 detail 并抛出 ApiError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          { detail: "采集器未启动" },
          { status: 503, statusText: "Service Unavailable" },
        ),
      ),
    );

    const error = await apiRequest("/market/overview").catch(
      (caught: unknown) => caught,
    );

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 503,
      kind: "http",
      detail: "采集器未启动",
      path: "/market/overview",
    });
    expect((error as ApiError).message).toContain("503");
    expect((error as ApiError).message).toContain("采集器未启动");
  });

  it("网络错误收敛为 status 0 的 ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));

    const error = await apiRequest("/health").catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 0, kind: "network" });
  });

  it("外部 AbortSignal 取消时抛出 AbortError", async () => {
    vi.stubGlobal("fetch", hangingFetch());
    const controller = new AbortController();

    const promise = apiRequest("/health", { signal: controller.signal });
    controller.abort();

    await expect(promise).rejects.toMatchObject({ name: "AbortError" });
  });

  it("超时抛出 status 408", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", hangingFetch());

    const promise = apiRequest("/health", { timeoutMs: 100 });
    const assertion = expect(promise).rejects.toMatchObject({
      status: 408,
      kind: "timeout",
    });
    await vi.advanceTimersByTimeAsync(120);
    await assertion;
  });
});
