import { useCallback, useEffect, useRef, useState } from "react";

import { API_BASE_URL } from "./client";
import type { MarketOverview } from "./types";

export interface OverviewStream {
  data: MarketOverview | undefined;
  error: Error | undefined;
  isPending: boolean;
  isFetching: boolean;
  isError: boolean;
  refetch: () => void;
}

/** 校验并解析 SSE 帧里的行情快照。 */
export function parseOverview(raw: string): MarketOverview {
  const payload = JSON.parse(raw) as MarketOverview;
  if (!payload || !Array.isArray(payload.instruments) || !payload.summary) {
    throw new Error("实时数据格式异常");
  }
  return payload;
}

/**
 * 行情总览走服务端推送：采集器每秒更新一次，服务端用一条长连接推给浏览器。
 * 浏览器不再发轮询请求；断线时 EventSource 会自动重连（服务端带 retry 提示）。
 */
export function useOverviewStream(): OverviewStream {
  const supported = typeof EventSource !== "undefined";
  const [data, setData] = useState<MarketOverview>();
  // 不支持 SSE 的环境在首次渲染就给出错误，不必等 effect 里再 setState。
  const [error, setError] = useState<Error | undefined>(
    () => (supported ? undefined : new Error("当前浏览器不支持实时推送，请更换浏览器。")),
  );
  const [isFetching, setIsFetching] = useState(supported);
  const [attempt, setAttempt] = useState(0);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    if (!supported) return;
    const source = new EventSource(`${API_BASE_URL}/stream/overview`);
    source.onopen = () => {
      if (alive.current) setError(undefined);
    };
    source.onmessage = (event) => {
      if (!alive.current) return;
      try {
        setData(parseOverview(event.data));
        setError(undefined);
      } catch (cause) {
        setError(cause instanceof Error ? cause : new Error("实时数据解析失败"));
      } finally {
        setIsFetching(false);
      }
    };
    source.onerror = () => {
      if (!alive.current) return;
      // EventSource 会自动重连；保留上一帧数据，只提示连接状态。
      setError(new Error("实时连接中断，正在重连…"));
      setIsFetching(false);
    };
    return () => {
      alive.current = false;
      source.close();
    };
  }, [attempt, supported]);

  const refetch = useCallback(() => {
    if (supported) setIsFetching(true);
    setAttempt((value) => value + 1);
  }, [supported]);

  return {
    data,
    error,
    isPending: data === undefined && error === undefined,
    isFetching,
    isError: error !== undefined,
    refetch,
  };
}
