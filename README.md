# OKX 行情分析与交易平台

面向 OKX 永续合约的生产级行情分析平台：Python 分层后端、FastAPI v1 只读 API、React + TypeScript 单页看板，以及一套可复现的研究与回测工具。

> 本版本已移除全部 demo / 模拟盘交易代码、配置和数据。交易所下单只保留在 CLI 的显式确认路径中；HTTP API 只读。

## 架构

~~~text
frontend/                  React 19 + TypeScript + Vite SPA
  src/api/                 typed API client + React Query hooks
  src/features/            overview / markets / signals / data-health / settings
  src/components/          设计系统组件
  src/lib/                 格式化与校验

src/trade/
  domain/                  纯业务规则：指标、结构、策略、退场、趋势跟随
  application/             用例编排：采集、市场查询、配置
  infrastructure/          OKX REST、JSONL 存储、配置、日志、历史下载
  interfaces/              FastAPI v1 API 与 argparse CLI
~~~

依赖方向固定为 **interfaces → application → domain**，infrastructure 由 application 通过窄接口调用；domain 不导入任何 I/O。详见 [架构说明](docs/ARCHITECTURE.md)。

## 快速开始

环境要求：Python 3.12+、uv、Node.js 20+。

~~~bash
uv sync
cp config/config.example.toml config/config.toml     # 填入本地配置（不要提交）
npm --prefix frontend ci
npm --prefix frontend run build

# 启动 API + 已构建的 React 看板 + 行情采集
uv run trade serve
# http://127.0.0.1:8000/        看板
# http://127.0.0.1:8000/docs    OpenAPI
# http://127.0.0.1:8000/api/v1/health
~~~

前端开发模式：

~~~bash
uv run trade serve --no-collect        # 终端 1：API :8000
npm --prefix frontend run dev          # 终端 2：Vite :5173，/api 自动代理
~~~

## 配置

配置默认从 config/config.toml 读取，也可用 --config 或 TRADE_CONFIG 指定。完整字段与校验规则见 [配置说明](docs/CONFIGURATION.md)。

~~~toml
[okx]
api_key = ""
secret_key = ""
passphrase = ""
base_url = "https://www.okx.com"

[market]
instruments = ["BTC-USDT-SWAP", "ETH-USDT-SWAP"]
bars = ["1m", "5m", "15m", "1H", "4H", "1D"]
candle_limit = 300

[data]
root = "data"
interval_seconds = 3

[logs]
root = "logs"
level = "INFO"
json = false

[server]
host = "127.0.0.1"
port = 8000
cors_origins = []          # 前后端分域时填写，例如 ["http://localhost:5173"]
admin_token = ""           # 后台 /admin 保存口令，留空则只读
~~~

一份 TOML 覆盖全部运行参数：程序不读任何环境变量，也没有 .env 文件。公开行情不需要密钥；密钥只从本地配置读取，API 的 /api/v1/config 始终脱敏，config/config.toml 已被 git 忽略且权限建议为 600。

## 常用命令

| 命令 | 说明 |
|---|---|
| trade serve | 启动 API、看板和可选采集线程 |
| trade collect-features --once | 采集一次多周期指标 |
| trade collect | 按配置持续采集 K 线与指标 |
| trade data-health | 检查缺口、延迟与采集错误 |
| trade download-history | 下载官方历史行情 |
| trade compact-data --root data | 压缩旧快照格式 |
| trade account | 只读查询实盘权益/持仓 |
| trade orders | 列出未成交订单 |
| trade check-auth | 验证实盘凭据 |
| trade order --confirm | 按配置提交实盘订单（不确认只预览） |

~~~bash
uv run trade data-health --inst-id BTC-USDT-SWAP --bars 1m,1H
~~~

## HTTP API

所有业务接口位于 /api/v1，默认只读，响应带 no-store 与安全头。完整契约见 [API 文档](docs/API.md) 或运行中的 /docs。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | /health | 存活探针 |
| GET | /system/status | 版本、采集器状态 |
| GET | /config | 脱敏配置 |
| GET | /market/overview | 标的概览与统计 |
| GET | /market/instruments/{id}/candles?bar=1H&limit=300 | K 线 |
| GET | /market/instruments/{id}/features | 多周期指标 |
| GET | /signals/trend | 日线趋势扫描 |
| GET | /features/latest?bar=1m | 横截面指标快照 |
| GET | /data/health | 数据完整性 |
| GET | /account/summary | 实盘账户只读快照（需管理令牌和交易所凭据） |

## 后台设置

访问 `/admin`（顶栏「后台」）可以调整行情采集、策略风险和交易默认参数。采集设置保存后立即生效，策略及交易预设供后续分析或明确确认的命令行操作使用，页面不会提交订单：

- **采集标的**：搜索 OKX 合约后添加，拖动列表左侧手柄调整顺序；列表顺序就是首页概览与行情列表的展示顺序，第一个标的作为主视角；
- **采集周期**：1m 到 1M，1Y 由月线聚合；1m 每轮都会刷新，其余周期按自身节奏错开；
- **刷新间隔**：1–300 秒，建议 3–10 秒。页面输入、采集计划和前端轮询均使用秒。周期本身更长时（如 1D 需要 1440 秒才有新 K 线）按较慢的一侧执行；保存前页面会列出各周期的实际节奏；
- **市场与分析**：调整合约、K 线周期、K 线数量与采集间隔；
- **策略与交易预设**：调整策略版本、风险比例、手续费滑点及后续命令行下单默认值。账户权益可设置或清除，读取接口不会回显数值。

写操作需要服务端配置管理令牌：

后台口令写在 `config/config.toml`：

~~~toml
[server]
admin_token = "换成你自己的随机串"
~~~

改完后执行 `docker compose up -d --force-recreate`（改代码时用 `make docker`），容器会读到新口令。令牌只在 TOML 里维护，不存在需要同步的第二份文件。留空则后台只读（`server.admin_write = false` 可彻底关闭写接口）。

设置会保存在后端运行状态中，采集器立即热更新并在服务重启后恢复。后台只允许修改市场、采集、交易预设与策略风险白名单字段。密钥、交易所连接、日志、服务监听、容器配置和本地文件位置不在后台页面返回或编辑。后台保存只写入 data/runtime.toml，其优先级高于 config.toml 里的默认值；删除该文件即回到 TOML 原始配置。

对应接口：`GET /api/v1/admin/settings`、`PUT /api/v1/admin/settings`（Bearer Token）。

## 数据布局

~~~text
<data.root>/
  klines/<bar>_<inst>.jsonl        已收盘 K 线，一行一根，追加写
  klines/live/<bar>_<inst>.json    正在形成的 K 线，原子替换
  features/latest/<bar>_<inst>.json
  features/<bar>/<inst>.jsonl     每根收盘 K 线一条指标快照
  collection_errors/*.jsonl       采集错误审计
~~~

采集器只追加已收盘 K 线，重启自动续采；读取端兼容旧快照格式，可用 compact-data 迁移。

## 测试与质量

~~~bash
uv run pytest                      # 后端单元 + API 测试
uv run ruff check src tests        # 静态检查
npm --prefix frontend run lint
npm --prefix frontend run test:run
npm --prefix frontend run build
~~~

CI 建议顺序：ruff → pytest → 前端 lint/test/build → 构建镜像。

## 部署

前后端是两个**独立构建产物 / 独立镜像**：后端是纯 Python API（`Dockerfile` → `trade-api`），前端是静态站（`Dockerfile.web` → `trade-web`，nginx）。`make docker` 会同时拉起两个容器；浏览器只访问前端端口，`/api` 由 nginx 同源反代到后端，所以界面与交互和单容器版本完全一致。

~~~bash
make docker          # 构建并启动 api + web
make docker-down     # 停止
~~~

| 产物 | 命令 | 说明 |
|---|---|---|
| 后端 wheel / sdist | `make build-backend` | `uv build` 输出到 `dist/`，不含前端 |
| 前端静态文件 | `make build-frontend` | 输出到 `frontend/dist/`，可放任意静态托管 |
| `trade-api` 镜像 | `Dockerfile` | 只跑 API，容器内监听 `0.0.0.0` + `[server] port`（当前 8001），映射到宿主 `127.0.0.1:8001` |
| `trade-web` 镜像 | `Dockerfile.web` | nginx 监听 8088，托管静态文件并反代 `/api` 到 `api:8001`（SSE 已关闭缓冲），映射到宿主 `8088` |

访问入口是 **http://127.0.0.1:8088**（前端），API 也可直连 8001；健康检查 `/api/v1/health` 两条路径都通。

容器以宿主机 UID/GID 运行，并把 data/、logs/ 直接 bind mount 到宿主机。入口以 root 读取只读挂载的 config/config.toml，复制到 /tmp 并降权到 trade 用户后启动 uvicorn；因此宿主机上权限 600 的配置文件也能用，HTTP 服务本身不以 root 运行。

**配置只有一个来源：`config/config.toml`。** 没有 .env，compose.yaml 里也没有变量插值：

| 项目 | 来源 |
|---|---|
| API 监听地址与端口 | `[server] port`（8001）；compose 用 `--host 0.0.0.0` 让容器可被 web 访问，并映射到宿主 `127.0.0.1:8001` |
| 前端端口 | `docker/nginx.conf`（8088）；compose 映射 `8088:8088` |
| 后台口令 | `[server] admin_token` |
| 容器 UID/GID | compose.yaml 的 `user: "1000:1000"`；`id -u` / `id -g` 不同时改这一行，并同步 `make fix-perms APP_UID=<uid> APP_GID=<gid>` |

改了配置或后端代码：`docker compose up -d --build api`；只改前端：`docker compose up -d --build web`；只改 TOML：`docker compose up -d --force-recreate api`。

**排障：api 反复重启并报 `/app/data is not writable by uid 1000`**
说明 `data/` 或 `logs/` 的属主不是容器运行 UID 1000（例如以 root 执行过旧版 `make fix-perms`，目录变成了 `0:0`）。修复：

~~~bash
make fix-perms     # 用 root 容器把两个目录改成 compose 使用的 1000:1000
docker compose up -d api
~~~

宿主机以 root 登录时不要直接把目录 chown 给 `0:0`；如果改过 compose 的 `user`，执行 `make fix-perms APP_UID=$(id -u) APP_GID=$(id -g)` 保持一致。

如果要把前端放到别的域名或纯静态托管：构建时设置 `VITE_API_BASE_URL=https://api.example.com/api/v1`，并把该域名加进 `[server] cors_origins`；同源部署（默认）不需要 CORS。

配置自检（读取的就是即将加载的那份 TOML）：

~~~bash
uv run trade-check          # 或 make check
~~~

生产环境请挂载 data/、logs/ 与 config/，并在反向代理层启用 TLS、请求体限制与访问日志。健康检查使用 /api/v1/health。

## 安全说明

- 交易所写操作只能通过 CLI 的 order 命令触发，且必须显式 --confirm；API 没有任何下单、撤单或改单端点。
- 密钥不进入日志、不进入 API 响应、不进入前端构建。
- 默认只监听 127.0.0.1；对外部署请置于反向代理之后并配置鉴权。
- 行情数据与研究结果不构成收益承诺。

## 文档

- [架构说明](docs/ARCHITECTURE.md)
- [配置说明](docs/CONFIGURATION.md)
- [API 契约](docs/API.md)
- [OKX API 参考](docs/OKX_API.md)
