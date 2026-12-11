# 配置说明

程序只有一个配置来源：`config/config.toml`。没有 .env 文件，也没有逐字段的环境变量覆盖——文件里写什么，运行时就跑什么。唯一的例外是 `TRADE_CONFIG`，它只用来指定"读哪个文件"，不改变任何配置值。

## 文件发现顺序

1. CLI --config 或环境变量 TRADE_CONFIG；
2. config/config.toml；
3. config.toml；
4. 内置默认值（仅公共行情可用）。

显式指定但不存在会报错；未指定且都不存在时使用默认值。示例见 config/config.example.toml，可用 `uv run trade-check` 自检。

## 字段与校验

### [okx]

- base_url 必须是 http(s) URL。
- proxy 留空跟随系统 HTTP(S)_PROXY；none/direct/off 强制直连；URL 固定代理。
- 容器使用 host 网络，与宿主机共享网络栈，所以 `127.0.0.1` 就是宿主机，可直接写
  `proxy = "http://127.0.0.1:7890"`。容器入口会清空继承来的 HTTP(S)_PROXY 变量，
  代理只在 TOML 里配置。
- 代理不可达时 Transport 会自动尝试 host.docker.internal、docker0 网关或直连，
  日志以 transport: 前缀记录切换。
- timeout_seconds 必须为正。
- 三项凭据齐全时 configured 为 true；公开行情不要求凭据。

### [market]

- instruments 至少一个，统一大写；列表第一个同时作为 CLI 命令的默认标的。
- bars 至少一个周期。
- candle_limit 1–300。

### [trade]

- td_mode: cross / isolated / cash。
- side: buy / sell。
- taker_fee_rate、slippage_rate 必须在 [0,1)，且合计小于 100%。
- 这些成本用于下单前的费用与滑点预估。

### [data] 与 [logs]

- data.interval_seconds：从 OKX 拉取行情（K 线、盘口、成交）的间隔，采集循环按此节拍唤醒。首页行情总览固定 1 秒刷新；K 线页跟随该间隔。
- 必须为正；周期本身较长时实际更新受 K 线周期限制。
- logs.level: DEBUG/INFO/WARNING/ERROR/CRITICAL。
- logs.json 为 true 时输出单行 JSON，便于采集到日志平台。

### [server]

- host / port：监听地址与端口，容器里同样生效（host 网络，无端口映射）。
- admin_token 为后台保存口令，留空表示后台只读；建议 >= 12 位随机串。
- admin_write 为 false 时彻底关闭写接口。
- cors_origins 为空时不下发 CORS 头；前后端分域时才需要配置。
- static_dir 默认 frontend/dist；生产镜像由构建阶段生成。

### [strategy]

- version: v3 / trend_rider / v2 / legacy / reversal。
- risk_per_trade 在 (0,1]；lot_size 为正。
- validation_report 指向独立验证报告，未通过验证的策略不会获得正式资格。

## 运行时覆盖（管理页）

管理页保存的设置写入 data/runtime.toml（容器里是 /app/data/runtime.toml），只覆盖
market / data / trade / strategy 里的白名单字段；这是唯一允许"覆盖 TOML"的机制，原因是
config/ 在容器里以只读方式挂载。删除该文件即可回到 TOML 的默认值。

## 密钥管理

- config/config.toml 已在 .gitignore 中，权限建议 600。
- 部署时挂载 config/ 即可（compose 默认只读挂载），不要烘进镜像。
- API /api/v1/config 不返回连接凭据、代理、日志设置、服务器设置或文件位置。账户权益仅返回已配置状态，日志不会记录凭据。
- 如果曾经把密钥写入仓库或截图，请在 OKX 控制台轮换。

## 配置检查

~~~bash
uv run trade-check            # 或 make check
uv run trade-check --skip-proxy   # 不探测代理连通性
~~~

检查同样的文件、同样的解析路径：凭据是否齐全、admin_token 是否过短、代理是否可达。
需要看解析后的完整配置（已脱敏）时：

~~~bash
uv run python - <<'PY'
from trade.infrastructure.config import AppConfig
print(AppConfig.load().as_dict())
PY
~~~
