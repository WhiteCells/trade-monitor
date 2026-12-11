import type {
  AdminSettings,
  CandlesResponse,
  DataHealthResponse,
  HealthStatus,
  C2CQuotesResponse,
  CatalogInstrument,
  InstrumentFeatures,
  InstrumentSummary,
  LatestFeaturesResponse,
  SettingsPayload,
} from "./types";

/** 基础路径优先读取构建期环境变量，否则使用同源 /api/v1。 */
const configuredBase = import.meta.env.VITE_API_BASE_URL?.trim();
export const API_BASE_URL = (configuredBase || "/api/v1").replace(/\/+$/, "");

const DEFAULT_TIMEOUT_MS = 15_000;

export type ApiErrorKind = "http" | "timeout" | "network";

interface ApiErrorOptions {
  status: number;
  kind: ApiErrorKind;
  detail: string;
  path: string;
  cause?: unknown;
}

/** 统一的 API 错误，保留 HTTP 状态码与后端 detail，便于 UI 展示。 */
export class ApiError extends Error {
  readonly status: number;
  readonly kind: ApiErrorKind;
  readonly detail: string;
  readonly path: string;

  constructor(message: string, options: ApiErrorOptions) {
    super(message, { cause: options.cause });
    this.name = "ApiError";
    this.status = options.status;
    this.kind = options.kind;
    this.detail = options.detail;
    this.path = options.path;
  }
}

export interface RequestOptions {
  signal?: AbortSignal;
  timeoutMs?: number;
  method?: "GET" | "PUT";
  body?: unknown;
  /** Bearer token for write endpoints. */
  token?: string;
}

function parseJson(raw: string): unknown {
  if (!raw.trim()) return null;
  try {
    return JSON.parse(raw) as unknown;
  } catch {
    return null;
  }
}

/** FastAPI 通常返回 { detail: string } 或 { detail: [{ msg }] }。 */
export function extractDetail(payload: unknown): string | null {
  if (payload === null || payload === undefined) return null;
  if (typeof payload === "string") return payload.trim() || null;
  if (typeof payload === "object" && payload !== null && "detail" in payload) {
    const detail = (payload as { detail: unknown }).detail;
    if (typeof detail === "string") return detail.trim() || null;
    if (Array.isArray(detail)) {
      const messages = detail
        .map((item) => {
          if (typeof item === "string") return item;
          if (item && typeof item === "object" && "msg" in item) {
            const msg = (item as { msg: unknown }).msg;
            return typeof msg === "string" ? msg : null;
          }
          return null;
        })
        .filter((item): item is string => Boolean(item));
      if (messages.length > 0) return messages.join("；");
    }
    if (detail !== null && typeof detail === "object") {
      try {
        return JSON.stringify(detail);
      } catch {
        return null;
      }
    }
  }
  return null;
}

function buildUrl(path: string): string {
  const normalized = path.startsWith("/") ? path : `/${path}`;
  return `${API_BASE_URL}${normalized}`;
}

/**
 * 带超时、外部 AbortSignal、错误解析的 fetch 封装。
 * 外部取消会抛出 AbortError（React Query 可识别），超时抛出 ApiError(408)。
 */
export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const controller = new AbortController();
  const externalSignal = options.signal;
  let timedOut = false;

  const forwardAbort = () => {
    controller.abort(externalSignal?.reason);
  };

  if (externalSignal) {
    if (externalSignal.aborted) {
      throw new DOMException("请求已取消", "AbortError");
    }
    externalSignal.addEventListener("abort", forwardAbort, { once: true });
  }

  const timeoutId = setTimeout(() => {
    timedOut = true;
    controller.abort(new DOMException("请求超时", "TimeoutError"));
  }, options.timeoutMs ?? DEFAULT_TIMEOUT_MS);

  try {
    const method = options.method ?? "GET";
    const headers: Record<string, string> = { Accept: "application/json" };
    if (options.body !== undefined) headers["Content-Type"] = "application/json";
    if (options.token) headers.Authorization = `Bearer ${options.token}`;

    const response = await fetch(buildUrl(path), {
      method,
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      credentials: "same-origin",
      signal: controller.signal,
    });

    if (!response.ok) {
      const raw = await response.text().catch(() => "");
      const payload = parseJson(raw);
      const detail =
        extractDetail(payload) ||
        raw.trim() ||
        response.statusText ||
        `HTTP ${response.status}`;
      throw new ApiError(
        `请求失败（HTTP ${response.status}）：${detail}`,
        {
          status: response.status,
          kind: "http",
          detail,
          path,
        },
      );
    }

    if (response.status === 204) {
      return undefined as T;
    }

    return (await response.json()) as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;

    if (controller.signal.aborted) {
      if (externalSignal?.aborted) {
        throw new DOMException("请求已取消", "AbortError");
      }
      if (timedOut) {
        throw new ApiError("请求超时，请稍后重试。", {
          status: 408,
          kind: "timeout",
          detail: "timeout",
          path,
          cause: error,
        });
      }
      throw new ApiError("请求已中断，请重试。", {
        status: 0,
        kind: "network",
        detail: "aborted",
        path,
        cause: error,
      });
    }

    throw new ApiError("无法连接到服务，请确认后端已启动。", {
      status: 0,
      kind: "network",
      detail: error instanceof Error ? error.message : String(error),
      path,
      cause: error,
    });
  } finally {
    clearTimeout(timeoutId);
    externalSignal?.removeEventListener("abort", forwardAbort);
  }
}

function withQuery(
  path: string,
  params: Record<string, string | number | undefined>,
): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) search.set(key, String(value));
  }
  const query = search.toString();
  return query ? `${path}?${query}` : path;
}

const instrumentPath = (instId: string) =>
  `/market/instruments/${encodeURIComponent(instId)}`;

/** 契约中的全部只读端点。 */
export const api = {
  health: (signal?: AbortSignal) =>
    apiRequest<HealthStatus>("/health", { signal }),

  instruments: (signal?: AbortSignal) =>
    apiRequest<InstrumentSummary[]>("/market/instruments", { signal }),

  c2cQuotes: (
    filters: { amount?: string; payment?: string; limit?: number } = {},
    signal?: AbortSignal,
  ) =>
    apiRequest<C2CQuotesResponse>(
      withQuery("/c2c/quotes", {
        amount: filters.amount?.trim() || undefined,
        payment: filters.payment && filters.payment !== "all" ? filters.payment : undefined,
        limit: filters.limit ?? 10,
      }),
      { signal, timeoutMs: 15_000 },
    ),

  catalog: (query: string, signal?: AbortSignal) =>
    apiRequest<CatalogInstrument[]>(
      withQuery("/market/catalog", { q: query.trim() || undefined, limit: 20 }),
      { signal, timeoutMs: 10_000 },
    ),

  candles: (
    instId: string,
    bar: string,
    limit = 300,
    signal?: AbortSignal,
  ) =>
    apiRequest<CandlesResponse>(
      withQuery(`${instrumentPath(instId)}/candles`, { bar, limit }),
      { signal },
    ),

  features: (instId: string, signal?: AbortSignal) =>
    apiRequest<InstrumentFeatures>(`${instrumentPath(instId)}/features`, {
      signal,
    }),

  latestFeatures: (bar = "1m", signal?: AbortSignal) =>
    apiRequest<LatestFeaturesResponse>(
      withQuery("/features/latest", { bar }),
      { signal },
    ),

  dataHealth: (signal?: AbortSignal) =>
    apiRequest<DataHealthResponse>("/data/health", { signal }),

  adminSettings: (signal?: AbortSignal) =>
    apiRequest<AdminSettings>("/admin/settings", { signal }),

  saveAdminSettings: (payload: SettingsPayload, token: string, signal?: AbortSignal) =>
    apiRequest<AdminSettings>("/admin/settings", {
      method: "PUT",
      body: payload,
      token,
      signal,
    }),
};
