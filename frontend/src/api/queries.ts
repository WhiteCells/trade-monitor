import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./client";
import type { AdminSettings, SettingsPayload } from "./types";

/** 统一 queryKey，避免不同页面缓存错位。 */
export const queryKeys = {
  health: ["health"] as const,
  config: ["config"] as const,
  instruments: ["market", "instruments"] as const,
  candles: (instId: string, bar: string, limit: number) =>
    ["market", "candles", instId, bar, limit] as const,
  features: (instId: string) => ["market", "features", instId] as const,
  latestFeatures: (bar: string) => ["features", "latest", bar] as const,
  dataHealth: ["data", "health"] as const,
  c2c: (filters: C2CFilters) => ["c2c", "quotes", filters] as const,
  adminSettings: ["admin", "settings"] as const,
};

/** 轮询统一关闭后台刷新，窗口失焦时不请求。 */
function polling(refetchInterval: number, staleTime: number) {
  return {
    refetchInterval,
    staleTime,
    refetchIntervalInBackground: false,
  } as const;
}

export function useHealth() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: ({ signal }) => api.health(signal),
    ...polling(15_000, 10_000),
  });
}

/**
 * Backend collection interval, clamped for polling. Falls back to 1s while the
 * settings request is still in flight, so the dashboard never looks stale.
 */
export function useCollectionInterval(): number {
  const { data } = useQuery({
    queryKey: queryKeys.adminSettings,
    queryFn: ({ signal }) => api.adminSettings(signal),
    ...polling(60_000, 30_000),
  });
  return clampInterval(data);
}

export function clampInterval(data: AdminSettings | undefined, minimum = 1_000, maximum = 300_000): number {
  const seconds = data?.data.interval_seconds ?? Number.NaN;
  if (!Number.isFinite(seconds) || seconds <= 0) return 1_000;
  return Math.min(maximum, Math.max(minimum, Math.round(seconds * 1000)));
}

// 行情总览改为服务端 SSE 推送（见 api/stream.ts），不再在前端轮询。
export { useOverviewStream as useMarketOverview } from "./stream";

export function useInstruments() {
  return useQuery({
    queryKey: queryKeys.instruments,
    queryFn: ({ signal }) => api.instruments(signal),
    ...polling(15_000, 10_000),
  });
}

export function useCandles(
  instId: string,
  bar: string,
  limit = 300,
  enabled = true,
) {
  const interval = useCollectionInterval();
  return useQuery({
    queryKey: queryKeys.candles(instId, bar, limit),
    queryFn: ({ signal }) => api.candles(instId, bar, limit, signal),
    enabled: enabled && Boolean(instId),
    ...polling(Math.max(5_000, interval), 1_000),
  });
}

export function useInstrumentFeatures(instId: string, enabled = true) {
  const interval = useCollectionInterval();
  return useQuery({
    queryKey: queryKeys.features(instId),
    queryFn: ({ signal }) => api.features(instId, signal),
    enabled: enabled && Boolean(instId),
    ...polling(interval, 1_000),
  });
}

export interface C2CFilters {
  /** 单笔法币金额（CNY）；空表示不限。 */
  amount?: string;
  /** all / aliPay / wxPay / bank。 */
  payment?: string;
  limit?: number;
}

/** C2C 报价：商家挂单变化不快，5 秒一次足够；筛选条件变化立即换 key。 */
export function useC2CQuotes(filters: C2CFilters = {}) {
  return useQuery({
    queryKey: queryKeys.c2c(filters),
    queryFn: ({ signal }) => api.c2cQuotes(filters, signal),
    placeholderData: (previous) => previous,
    ...polling(5_000, 3_000),
  });
}

export function useLatestFeatures(bar = "1m") {
  return useQuery({
    queryKey: queryKeys.latestFeatures(bar),
    queryFn: ({ signal }) => api.latestFeatures(bar, signal),
    ...polling(15_000, 10_000),
  });
}

export function useDataHealth() {
  return useQuery({
    queryKey: queryKeys.dataHealth,
    queryFn: ({ signal }) => api.dataHealth(signal),
    ...polling(15_000, 10_000),
  });
}

export function useAdminSettings() {
  return useQuery({
    queryKey: queryKeys.adminSettings,
    queryFn: ({ signal }) => api.adminSettings(signal),
    ...polling(10_000, 5_000),
  });
}

export function useSaveAdminSettings() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ payload, token }: { payload: SettingsPayload; token: string }) =>
      api.saveAdminSettings(payload, token),
    onSuccess: (data) => {
      client.setQueryData(queryKeys.adminSettings, data);
      void client.invalidateQueries({ queryKey: queryKeys.config });
      void client.invalidateQueries({ queryKey: ["market"] });
      void client.invalidateQueries({ queryKey: ["signals"] });
      void client.invalidateQueries({ queryKey: ["system"] });
    },
  });
}

