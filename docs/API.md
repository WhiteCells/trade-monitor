# HTTP API 契约（/api/v1）

Base URL：/api/v1。交互式文档：/docs，OpenAPI：/openapi.json。

## 通用约定

- 只读：没有下单、撤单、改单端点。
- 缓存：API 响应 Cache-Control: no-store。
- 安全头：X-Content-Type-Options、X-Frame-Options、Referrer-Policy、Permissions-Policy、CSP。
- 请求 ID：响应头 X-Request-ID；客户端可传入同名头复用。
- 错误：{ "detail": "..." }；校验错误为 FastAPI 422 结构。
- 时间：ISO 8601 UTC，Z 结尾；K 线 ts 为毫秒时间戳。
- 数值：不可用字段为 null，前端必须降级展示。

## 系统

### GET /health

~~~json
{ "status": "ok", "version": "1.0.0", "uptime_seconds": 12.3, "time": "2026-11-19T07:00:00Z" }
~~~

### GET /system/status

~~~json
{
  "version": "1.0.0",
  "server_time": "2026-11-19T07:00:00Z",
  "collector": {
    "enabled": true, "running": true, "bar": "1m, 5m, 15m",
    "instruments": 16, "last_run_at": "2026-11-19T07:00:00Z",
    "last_written": 2, "last_error": null, "consecutive_failures": 0
  }
}
~~~

### GET /config

只返回市场、数据节奏、交易预设与策略风险参数。连接凭据、连接地址、代理、日志、服务器设置、容器设置、账户权益数值和本地文件位置均不包含在响应中。

## 市场

### GET /c2c/quotes

`?payment=all|aliPay|wxPay|bank&amount=<CNY 金额>&limit=1..50` 返回 C2C 买卖两侧的商家挂单：
`quotes.buy` 是"你用 CNY 买 USDT"的报价（价格从低到高），`quotes.sell` 是"你卖 USDT 收 CNY"的报价（价格从高到低）。
`amount` 会按挂单的最低/最高限额和商家可用数量过滤；服务端缓存 5 秒。

示例：

```json
{"collected_at":"...","base_currency":"USDT","quote_currency":"CNY",
 "matched_counts":{"buy":200,"sell":200},
 "quotes":{"buy":[{"price":"6.64","available_amount":"21919.54","min_amount":"5000.00","max_amount":"20000.00","payment_methods":["aliPay"],"merchant":"..."}],"sell":[]}}
```

### GET /market/overview

`price` 取正在形成的那根 1m K 线的实时收盘价（采集器每个周期重写 `data/klines/live/`），
因此每秒都变；RSI/ATR% 等指标仍按**已收盘** K 线计算，属于分析口径，不是实时值。

`change_1d_pct` 为日线涨跌幅，按**北京时间（UTC+8）自然日**计算：参考价取当日 00:00 那一小时 K 线的开盘价，价格为最新价。与 `change_24h_pct` 的滚动 24 小时口径不同。

~~~json
{
  "generated_at": "2026-11-19T07:00:00Z",
  "summary": { "total": 16, "stale": 0 },
  "instruments": [{
    "inst_id": "BTC-USDT-SWAP",
    "price": 63486.3,
    "change_24h_pct": -1.671,
    "change_1d_pct": 0.842,
    "high_24h": 64926.6,
    "low_24h": 62009.3,
    "volume_24h": 800306781.0,
    "rsi": 58.7,
    "atr_pct": 0.92,
    "funding_rate": -0.00013,
    "updated_at": "2026-11-19T06:23:01Z",
    "freshness_seconds": 2219.0,
    "stale": false
  }],
  "collector": { "...": "同上" }
}
~~~

### GET /stream/overview（SSE）

行情总览的服务端推送：一条长连接，按采集间隔（`data.interval_seconds`，限制在 1–5 秒）持续推送与 `GET /market/overview` 相同的数据帧。首页、行情列表和详情页直接订阅它，前端不再轮询，刷新节拍由服务端采集器决定。

~~~text
retry: 3000

id: 0
data: {"generated_at":"...","instruments":[...],"summary":{...},"collector":{...}}
~~~

- 响应头 `Content-Type: text/event-stream`、`Cache-Control: no-cache`。
- 客户端断开即停止生成；服务端读取失败时发一行注释帧 `: keep-alive`，不会中断连接。
- 浏览器断线后按 `retry` 自动重连，重连期间页面保留上一帧数据并提示"正在重连"。

### GET /market/instruments

返回 InstrumentSummary 数组。

### GET /market/instruments/{inst_id}

单个标的摘要；未知标的 404。

### GET /market/instruments/{inst_id}/candles

查询参数：bar（默认 1H）、limit（1–1500，默认 300）。

返回已收盘 K 线，并合并 klines/live 中正在形成的最后一根（confirm=false）。

~~~json
{ "inst_id": "BTC-USDT-SWAP", "bar": "1H",
  "candles": [{ "ts": 1795060800000, "open": 63170.1, "high": 63733.3,
                "low": 63164.7, "close": 63557.7, "volume": 660760.26, "confirm": true }] }
~~~

未知周期 400，无数据 404。

### GET /market/instruments/{inst_id}/features

返回该标的在 features/latest 中的全部周期快照：

~~~json
{ "inst_id": "BTC-USDT-SWAP", "updated_at": "...",
  "bars": [{ "bar": "1H", "price": 63486.3, "rsi": 58.7,
             "macd": { "macd": 28.7, "signal": 23.4, "histogram": 5.3 },
             "volume": { "value": 259764.69, "sma": 595003.7, "ratio": 0.44 },
             "levels": { "nearest_support": 63300.0, "nearest_resistance": 64772.5 },
             "atr": 581.98, "period_high": 67487.4, "period_low": 61931.1,
             "funding_rate": 0.0001, "long_short_ratio": 1.2 }] }
~~~

### GET /features/latest?bar=1m

横截面快照：inst_id、price、rsi、macd_histogram、volume_ratio、最近支撑压力、周期高低、资金费率、多空比。

## 数据健康

### GET /data/health?bars=1m,1H

~~~json
{ "generated_at": "...", "ok": false,
  "instruments": [{ "inst_id": "BTC-USDT-SWAP", "bar": "1m", "rows": 318,
                    "last_ts": "2026-11-19T06:21:00Z", "lag_seconds": 3076.1,
                    "gaps": 0, "ok": false, "issues": ["已收盘K线超过3根周期未更新"] }],
  "errors": [] }
~~~

## 账户（可选）

### GET /account/summary

需要管理口令对应的 Bearer 认证及完整实盘凭据。未配置管理口令或凭据返回 503；交易所拒绝返回 502。响应包含 total_equity、usdt_equity、balances、positions。

### GET /account/orders

未成交订单列表。同样需要管理口令认证和完整凭据。

## 前端托管

构建后的 frontend/dist 由同一进程托管：

- /assets/*：带 immutable 缓存。
- 其它非 /api 路径回退 index.html，支持 BrowserRouter。
- 未构建时返回 404 与提示。

## 后台设置（写操作）

后台页面 `/admin` 使用以下接口。读取公开，写入需要管理口令对应的 Bearer 认证。

### GET /admin/settings

~~~json
{
  "market": { "instruments": ["BTC-USDT-SWAP"], "bars": ["1m", "5m"], "candle_limit": 300 },
  "data": { "interval_seconds": 5, "analytics_interval_seconds": 10 },
  "trade": { "td_mode": "cross", "side": "buy", "ord_type": "market", "size": "1", "taker_fee_rate": 0.0005, "slippage_rate": 0.0002 },
  "strategy": { "version": "v3", "account_equity_configured": false, "contract_value": null, "lot_size": 1, "risk_per_trade": 0.0025 },
  "collector": { "running": true, "generation": 2, "instruments": 1, "instruments_list": ["BTC-USDT-SWAP"],
                 "interval_seconds": 5, "last_reload_at": "2026-11-20T02:18:00Z", "last_error": null },
  "limits": { "bars": [{ "value": "1m", "derived": false, "note": null }],
              "min_interval_seconds": 1, "max_interval_seconds": 300, "min_analytics_interval_seconds": 1,
              "max_analytics_interval_seconds": 3600, "max_instruments": 60,
              "strategies": ["v3", "trend_rider", "v2", "legacy", "reversal"] },
  "write_enabled": true
}
~~~

### PUT /admin/settings

~~~json
{
  "market": { "instruments": ["BTC-USDT-SWAP", "ETH-USDT-SWAP"], "bars": ["1m", "1H"] },
  "data": { "interval_seconds": 5, "analytics_interval_seconds": 15 },
  "trade": { "td_mode": "cross", "side": "buy", "ord_type": "market", "size": "1" },
  "strategy": { "version": "v3", "risk_per_trade": 0.005 }
}
~~~

字段均可省略，省略表示保留当前值。采集间隔使用整数秒。账户权益可以设置或清除，读取响应只说明是否已设置，不返回数值。所有区块和子字段均采用白名单验证，合约 ID、周期、枚举和数值范围不符合要求时返回 422。

`market.instruments` 的数组顺序会被原样保留：它既是采集顺序，也是首页概览与行情列表的展示顺序。只调整顺序（标的集合不变）同样是一次有效写入，并会触发热更新。

| 状态码 | 含义 |
|---|---|
| 200 | 已保存并热更新，返回 `applied`（generation、生效的标的/周期/间隔） |
| 401 / 403 | 缺少或错误的 Bearer Token |
| 422 | 参数不合法（周期未知、间隔越界、标的过多或字段不允许等），不会写入任何设置 |
| 503 | 服务端未开启设置保存 |

保存会原子写入运行设置，立即更新采集器和市场缓存。策略与交易预设应用于后续分析或命令行调用，此接口不会提交订单。响应不包含配置文件、数据目录或覆盖文件位置。

