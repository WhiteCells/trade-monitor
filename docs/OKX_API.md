# OKX 官方 API 接口说明

本文档记录本项目当前使用的 OKX v5 REST API。接口定义以 OKX 官方文档为准；下文中的示例值仅用于说明格式，不是实际账户数据。

官方参考文档：[OKX API v5 Documentation](https://www.okx.com/docs-v5/en/)

## 1. 基本信息

| 项目 | 内容 |
| --- | --- |
| API 根地址 | `https://www.okx.com` |
| 本项目代理 | 写在 `[okx] proxy`（容器内用宿主机局域网地址） |
| API 版本 | v5 |
| 公共行情接口 | 不需要鉴权 |
| 账户和交易接口 | 需要 API Key、Secret Key、Passphrase |

本项目使用 Python 标准库发送 HTTP 请求。代码里没有内置默认代理，优先级为：`[okx] proxy` / `OKX_PROXY` 填 URL → 用该代理；填 `none`（或 `direct`/`off`）→ 强制直连；留空 → 不安装 `ProxyHandler`，由 urllib 按标准行为读取系统 `HTTP_PROXY`/`HTTPS_PROXY`，两者都没有则直连。配置示例见 [`config/config.example.toml`](../config/config.example.toml)。

## 1.1 产品 ID（`instId`）

`instId`（Instrument ID）是 OKX 为每个交易产品分配的唯一标识。它不是任意填写的交易对字符串，必须使用 OKX 当前产品列表中存在的完整 ID，并区分大小写。当前项目的默认值是：

```text
BTC-USDT-SWAP
```

这个 ID 表示 **BTC/USDT 计价的 USDT 本位永续合约**。

常见格式如下：

| 产品类型 | `instId` 示例 | 含义 |
| --- | --- | --- |
| 现货（SPOT） | `BTC-USDT` | BTC 现货，以 USDT 计价 |
| USDT 本位永续（SWAP） | `BTC-USDT-SWAP` | BTC 永续合约，保证金/结算币为 USDT |
| 币本位永续（SWAP） | `BTC-USD-SWAP` | BTC 永续合约，通常以 BTC 作为结算币 |
| USDT 本位交割合约（FUTURES） | `BTC-USDT-250627` | 2025-06-27 到期的 BTC/USDT 交割合约，日期格式为 `YYMMDD` |
| 期权（OPTION） | `BTC-USD-250627-100000-C` | 到期日、行权价为 100000 的看涨期权 |

本项目的 K 线、订单簿和交易接口都通过 `instId` 指定产品。例如：

```text
GET /api/v5/market/candles?instId=BTC-USDT-SWAP&bar=1m&limit=200
GET /api/v5/market/books?instId=BTC-USDT-SWAP&sz=20
```

### 查询有效产品 ID

不要手工猜测产品 ID。可以调用 OKX 官方公共接口查询当前可交易产品：

```http
GET /api/v5/public/instruments?instType=SWAP
```

也可以按标的筛选：

```http
GET /api/v5/public/instruments?instType=SWAP&uly=BTC-USDT
```

主要参数：

| 参数 | 必填 | 示例 | 说明 |
| --- | --- | --- | --- |
| `instType` | 是 | `SPOT`、`SWAP`、`FUTURES`、`OPTION` | 产品类型 |
| `uly` | 否 | `BTC-USDT` | 合约标的，例如 USDT 本位合约族 |
| `instFamily` | 否 | `BTC-USDT` | 产品族 |
| `instId` | 否 | `BTC-USDT-SWAP` | 精确查询一个产品 |

回包示例：

```json
{
  "code": "0",
  "msg": "",
  "data": [
    {
      "instType": "SWAP",
      "instId": "BTC-USDT-SWAP",
      "baseCcy": "BTC",
      "quoteCcy": "USDT",
      "settleCcy": "USDT",
      "ctVal": "0.01",
      "ctValCcy": "BTC",
      "tickSz": "0.1",
      "lotSz": "1",
      "minSz": "1",
      "state": "live"
    }
  ]
}
```

下单前应重点检查：

- `state` 是否为 `live`；
- `tickSz`，价格必须符合价格最小变动单位；
- `lotSz` 和 `minSz`，数量必须符合下单数量精度和最小数量；
- `settleCcy`，确认结算币与账户资金配置一致；
- `ctVal`，确认一张合约代表的标的数量，避免把张数误当成币数量。

项目配置中通过 `market.inst_id` 设置产品 ID：

```toml
[market]
inst_id = "BTC-USDT-SWAP"
```

如果改成现货，应同时使用适合现货的 `td_mode = "cash"`；如果改成其他合约，应重新确认合约面值、最小数量、价格精度和账户持仓模式。

## 2. 请求鉴权

私有接口需要以下请求头：

```http
OK-ACCESS-KEY: <apiKey>
OK-ACCESS-SIGN: <base64(HMAC-SHA256)>
OK-ACCESS-TIMESTAMP: <ISO-8601 UTC timestamp>
OK-ACCESS-PASSPHRASE: <passphrase>
Content-Type: application/json
```

签名原文为：

```text
timestamp + method + requestPath + body
```

其中：

- `timestamp` 例如 `2026-11-02T04:00:00.123Z`；
- `method` 使用大写 HTTP 方法，如 `GET`、`POST`；
- `requestPath` 包含路径和查询字符串，例如 `/api/v5/trade/order?instId=BTC-USDT-SWAP`；
- GET 请求的 `body` 为空字符串；
- 使用 Secret Key 对签名原文执行 HMAC-SHA256，再进行 Base64 编码。

Python 示例：

```python
import base64
import hashlib
import hmac

prehash = timestamp + method + request_path + body
signature = base64.b64encode(
    hmac.new(secret_key.encode(), prehash.encode(), hashlib.sha256).digest()
).decode()
```

## 3. 统一返回格式

OKX 通常返回如下结构：

```json
{
  "code": "0",
  "msg": "",
  "data": []
}
```

- `code = "0"` 表示请求成功；
- `msg` 是错误或说明信息；
- `data` 是接口数据；
- 本项目在 `code` 非 `0` 时抛出 `OkxApiError`。

## 4. 获取 K 线

### 请求

```http
GET /api/v5/market/candles?instId=BTC-USDT-SWAP&bar=1m&limit=200
```

参数：

| 参数 | 必填 | 示例 | 说明 |
| --- | --- | --- | --- |
| `instId` | 是 | `BTC-USDT-SWAP` | 产品 ID，合约示例为 USDT 永续合约 |
| `bar` | 否 | `1m`、`5m` | K 线周期，本项目默认读取 1m 和 5m |
| `limit` | 否 | `200` | 返回条数，本项目最多请求 300 条 |
| `after` | 否 | 毫秒时间戳 | 游标：获取请求时间戳之前的更早数据 |
| `before` | 否 | 毫秒时间戳 | 游标：获取请求时间戳之后的更新数据 |

### 返回批次和时间语义

这是一个**批量 K 线接口**。`limit=200` 表示最多返回 200 根 K 线，而不是只返回本次请求时刻的一根数据。每根数据的 `ts` 是该 K 线自身的开始时间，与客户端发起 HTTP 请求的时间不同。

不传 `after` 和 `before` 时，OKX 返回当前最新的一批数据。比如请求 `bar=1m&limit=200`，结果通常是最近 200 个 1 分钟周期；最后一根可能仍在形成中。`confirm=0` 表示当前周期尚未结束，`confirm=1` 表示该周期已经确认。

本项目当前的 `candles()` 调用没有传时间游标，因此每秒采集时会重复读取最新批次：

- `1m` K 线在同一分钟内可能重复返回，只有最后一根未确认 K 线会变化；
- `5m` K 线在同五分钟内同样会重复返回；
- 指标快照按秒保存是为了保留实时变化；
- 如果把每次批次原样追加到 K 线文件，会出现重复批次，不能把每一批直接当成全新的历史数据。

需要历史翻页或增量读取时，应保存上一批的 `ts`，再通过 `after`、`before` 游标请求。`after` 用于向更早的历史翻页，`before` 用于查询指定时间戳之后的更新数据。写入长期历史库时，应以 `instId + bar + ts` 去重。

### 原始回包

```json
{
  "code": "0",
  "msg": "",
  "data": [
    [
      "1793591940000",
      "78642.74",
      "78650.10",
      "78590.91",
      "78590.91",
      "10087.25",
      "100.8725",
      "7930812.710797",
      "0"
    ]
  ]
}
```

每根 K 线数组的字段顺序：

| 下标 | 字段 | 含义 |
| --- | --- | --- |
| 0 | `ts` | 开始时间，毫秒时间戳 |
| 1 | `o` | 开盘价 |
| 2 | `h` | 最高价 |
| 3 | `l` | 最低价 |
| 4 | `c` | 收盘价 |
| 5 | `vol` | 成交量 |
| 6 | `volCcy` | 成交量（币） |
| 7 | `volCcyQuote` | 成交量（计价货币） |
| 8 | `confirm` | `1` 已确认，`0` 当前未完成 |

本项目会把 OKX 数组转换为带字段名的字典，并按时间正序返回：

```json
{
  "ts": 1793591940000,
  "open": 78642.74,
  "high": 78650.10,
  "low": 78590.91,
  "close": 78590.91,
  "volume": 10087.25,
  "volume_currency": 100.8725,
  "volume_quote": 7930812.710797,
  "confirm": 0
}
```

## 5. 获取交易订单簿

### 请求

```http
GET /api/v5/market/books?instId=BTC-USDT-SWAP&sz=20
```

参数：

| 参数 | 必填 | 示例 | 说明 |
| --- | --- | --- | --- |
| `instId` | 是 | `BTC-USDT-SWAP` | 产品 ID |
| `sz` | 否 | `20` | 买卖盘档位数，本项目最多请求 400 |

### 回包

```json
{
  "code": "0",
  "msg": "",
  "data": [
    {
      "asks": [["78650.10", "12", "0", "1"]],
      "bids": [["78650.00", "8", "0", "2"]],
      "ts": "1793591940123",
      "checksum": "123456789",
      "seqId": "987654321"
    }
  ]
}
```

买卖盘档位通常为 `[价格, 数量, 订单数量信息, 订单数]`。项目会保留 OKX 返回的原始订单簿对象，并写入 `data/order_book/<instId>.jsonl`。

## 6. 获取账户余额

### 请求

```http
GET /api/v5/account/balance
```

这是鉴权接口。本项目没有传 `ccy`，因此请求账户整体余额。

### 回包

```json
{
  "code": "0",
  "msg": "",
  "data": [
    {
      "adjEq": "10000",
      "totalEq": "10000",
      "isoEq": "0",
      "details": [
        {
          "ccy": "USDT",
          "eq": "10000",
          "cashBal": "10000",
          "availBal": "10000",
          "availEq": "10000",
          "frozenBal": "0"
        }
      ]
    }
  ]
}
```

本项目的 `account_balance()` 返回 `data[0]`。

## 7. 查询未完成订单

### 请求

```http
GET /api/v5/trade/orders-pending?instId=BTC-USDT-SWAP&ordType=limit
```

参数：

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `instId` | 否 | 过滤产品 ID |
| `ordType` | 否 | 过滤订单类型，例如 `limit`、`market`、`trigger` |

### 回包

```json
{
  "code": "0",
  "msg": "",
  "data": [
    {
      "instId": "BTC-USDT-SWAP",
      "ordId": "251078976123456789",
      "clOrdId": "client-order-001",
      "tdMode": "cross",
      "side": "buy",
      "ordType": "limit",
      "px": "78000",
      "sz": "1",
      "accFillSz": "0",
      "state": "live",
      "cTime": "1793591940000"
    }
  ]
}
```

## 8. 查询订单详情

### 请求

```http
GET /api/v5/trade/order?instId=BTC-USDT-SWAP&ordId=251078976123456789
```

参数：

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `instId` | 是 | 产品 ID |
| `ordId` | 与 `clOrdId` 二选一 | OKX 订单 ID |
| `clOrdId` | 与 `ordId` 二选一 | 客户端自定义订单 ID |

### 回包

返回结构与未完成订单中的订单对象相同，完整字段以 OKX 实际响应为准。本项目的 `order()` 返回 `data[0]`。

## 9. 设置杠杆

### 请求

```http
POST /api/v5/account/set-leverage
Content-Type: application/json

{
  "instId": "BTC-USDT-SWAP",
  "lever": "5",
  "mgnMode": "cross",
  "posSide": "long"
}
```

参数：

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `instId` | 是 | 产品 ID |
| `lever` | 是 | 杠杆倍数，字符串形式传递 |
| `mgnMode` | 是 | `cross` 全仓或 `isolated` 逐仓 |
| `posSide` | 双向持仓时需要 | `long` 或 `short` |

### 回包

```json
{
  "code": "0",
  "msg": "",
  "data": [
    {
      "instId": "BTC-USDT-SWAP",
      "lever": "5",
      "mgnMode": "cross",
      "posSide": "long"
    }
  ]
}
```

## 10. 下普通订单

### 请求地址

```http
POST /api/v5/trade/order
Content-Type: application/json
```

### 市价单请求体

```json
{
  "instId": "BTC-USDT-SWAP",
  "tdMode": "cross",
  "side": "buy",
  "ordType": "market",
  "sz": "1"
}
```

### 限价单请求体

```json
{
  "instId": "BTC-USDT-SWAP",
  "tdMode": "cross",
  "side": "buy",
  "ordType": "limit",
  "px": "78000",
  "sz": "1",
  "posSide": "long",
  "reduceOnly": "false"
}
```

主要字段：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `instId` | 是 | 产品 ID |
| `tdMode` | 是 | `cross`、`isolated` 或现货模式 `cash` |
| `side` | 是 | `buy` 或 `sell` |
| `ordType` | 是 | `market` 或 `limit` 等 |
| `sz` | 是 | 下单数量，合约通常是张数 |
| `px` | 限价单需要 | 委托价格 |
| `posSide` | 双向持仓时需要 | `long` 或 `short` |
| `reduceOnly` | 可选 | `true` 表示只减仓 |
| `attachAlgoOrds` | 可选 | 附带止盈止损条件 |

### 附带止盈止损

普通订单可附带如下字段：

```json
{
  "instId": "BTC-USDT-SWAP",
  "tdMode": "cross",
  "side": "buy",
  "ordType": "market",
  "sz": "1",
  "attachAlgoOrds": [
    {
      "slTriggerPx": "77000",
      "slOrdPx": "-1",
      "tpTriggerPx": "80000",
      "tpOrdPx": "-1"
    }
  ]
}
```

`-1` 表示触发后按市价执行。项目的 `stop_loss_price`、`take_profit_price` 会转换成这些字段。

### 回包

```json
{
  "code": "0",
  "msg": "",
  "data": [
    {
      "clOrdId": "",
      "ordId": "251078976123456789",
      "tag": ""
    }
  ]
}
```

下单接口返回订单 ID，不代表订单已经成交。应继续使用查询订单接口确认 `state`、`accFillSz` 和成交均价。

## 11. 下条件/算法订单

### 请求地址

```http
POST /api/v5/trade/order-algo
Content-Type: application/json
```

### 触发单请求体

```json
{
  "instId": "BTC-USDT-SWAP",
  "tdMode": "cross",
  "side": "buy",
  "ordType": "trigger",
  "sz": "1",
  "triggerPx": "78000",
  "orderPx": "-1",
  "posSide": "long"
}
```

止盈止损字段示例：

```json
{
  "instId": "BTC-USDT-SWAP",
  "tdMode": "cross",
  "side": "sell",
  "ordType": "conditional",
  "sz": "1",
  "slTriggerPx": "77000",
  "slOrdPx": "-1",
  "tpTriggerPx": "80000",
  "tpOrdPx": "-1"
}
```

常用字段：

| 字段 | 说明 |
| --- | --- |
| `ordType` | `trigger`、`conditional`、`oco` 等算法订单类型 |
| `triggerPx` | 触发价格 |
| `orderPx` | 触发后的委托价格，`-1` 为市价 |
| `slTriggerPx` / `slOrdPx` | 止损触发价 / 委托价 |
| `tpTriggerPx` / `tpOrdPx` | 止盈触发价 / 委托价 |

### 回包

```json
{
  "code": "0",
  "msg": "",
  "data": [
    {
      "algoId": "251078976123456789",
      "clOrdId": ""
    }
  ]
}
```

项目在 `ord_type` 为 `trigger`、`conditional`、`oco` 或 `move_order_stop` 时调用此接口。

## 12. 撤销订单

### 请求

```http
POST /api/v5/trade/cancel-order
Content-Type: application/json

{
  "instId": "BTC-USDT-SWAP",
  "ordId": "251078976123456789"
}
```

`ordId` 和 `clOrdId` 至少提供一个。

### 回包

```json
{
  "code": "0",
  "msg": "",
  "data": [
    {
      "clOrdId": "",
      "ordId": "251078976123456789",
      "sCode": "0",
      "sMsg": ""
    }
  ]
}
```

## 13. 本项目命令与接口对应关系

| 命令 | 使用接口 | 是否鉴权 |
| --- | --- | --- |
| `trade candles` | `/api/v5/market/candles` | 否 |
| `trade order-book` | `/api/v5/market/books` | 否 |
| `trade collect-once` | K 线、订单簿 | 否 |
| `trade collect` | 每秒重复读取 K 线、订单簿并计算指标 | 否 |
| `trade orders` | `/api/v5/trade/orders-pending` | 是 |
| `trade order --confirm` | 设置杠杆后调用普通单或算法单（默认只预览） | 是 |

指标 MA、MACD、KDJ、VOLUME、RSI、ATR、ADX、DMI、窗口 VWAP、近似 Volume Profile 在本地根据 K 线计算，不对应单独的 OKX REST 指标接口。K 线周期默认包括 `1m`、`5m`、`15m`、`1H`、`4H`。衍生品指标通过公开接口获取；主动买卖量/CVD 由逐笔成交中 `side` 和 `sz` 计算。逐笔成交跟随采集循环获取；未平仓量、资金费率、标记/指数价格和强平订单按 `data.analytics_interval_seconds` 轮询，默认 10 秒。结果按以下目录写入：

```text
data/
├── klines/<周期>_<产品>.jsonl
├── order_book/<产品>.jsonl
├── indicators/<指标>/<周期>/<产品>.jsonl
│   ├── atr/、adx/、vwap/、volume_profile/ ...
│   └── trade_flow/trades/<产品>.jsonl
├── derivatives/
│   ├── open_interest/<产品>.jsonl
│   ├── funding_rate/<产品>.jsonl
│   ├── mark_price/<产品>.jsonl
│   ├── index_ticker/<产品>.jsonl
│   ├── basis/<产品>.jsonl
│   └── liquidations/<产品>.jsonl
├── order_flow/trades/<产品>.jsonl
├── state/trade_flow/<产品>.json
└── collection_errors/<接口名称>.jsonl
```

| 数据 | OKX V5 接口 |
| --- | --- |
| 未平仓量 | `GET /api/v5/public/open-interest` |
| 资金费率 | `GET /api/v5/public/funding-rate` |
| 标记价格 | `GET /api/v5/public/mark-price` |
| 指数价格 | `GET /api/v5/market/index-tickers` |
| 强平订单 | `GET /api/v5/public/liquidation-orders` |
| 逐笔成交 | `GET /api/v5/market/trades` |

VWAP 和 Volume Profile 使用接口返回的 K 线窗口，不等同于从 UTC 日开盘或逐笔成交构建的精确盘口分布。Volume Profile 按每根 K 线的典型价对成交额分桶，因此是近似值。CVD 是从采集启动时接口返回的最近成交批次开始累计；之后按 `tradeId` 去重，进程重启后从本地状态继续。若采集间隔内新增逐笔超过接口返回上限，CVD 可能漏记；需要完整逐笔历史时应接 WebSocket 并做断线补偿。接口单独失败时错误会写入 `collection_errors/`，其他公开行情仍继续采集。

